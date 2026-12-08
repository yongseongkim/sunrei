"""
Assemble a v2 sunrei.json (Source -> Sunrei -> SunreiSpot -> Place) from anime_info.json + locations.json.

Usage:
    python3 .claude/scripts/animepilgrimage/assemble_sunrei.py \\
        --slug shoshimin \\
        --workspace .claude/workspace/animepilgrimage

Reads:
    {workspace}/{slug}/anime_info.json   (output of fetch_info.py)
    {workspace}/{slug}/locations.json    (output of reverse_geocode.py)

Writes:
    {workspace}/{slug}/sunrei.json       (CreateSunreiRequest + _source block)

The output is consumed by .claude/scripts/sunrei/create.py (Step 3).
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from _common import (
    ANIME_SITE_BASE,
    JP_PREFECTURES,
    VALID_PLACE_CATEGORIES,
    is_valid_coordinates,
    read_json,
    truncate,
    write_json_atomic,
)

TITLE_MAX = 128
SUMMARY_MAX = 200
CONTEXT_MAX = 2000
PLACE_NAME_MAX = 200
PLACE_ADDRESS_MAX = 300
TAG_LABEL_MAX = 64


def pick_localized(d, prefer: list[str]) -> str:
    if not isinstance(d, dict):
        return ""
    for key in prefer:
        v = d.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    for v in d.values():
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def pick_localized_list(d, prefer: list[str]) -> list[str]:
    if not isinstance(d, dict):
        return []
    for key in prefer:
        v = d.get(key)
        if isinstance(v, list) and v:
            return [s.strip() for s in v if isinstance(s, str) and s.strip()]
    return []


def top_prefecture(places: list[dict]) -> tuple[str, str] | None:
    pref_counts: Counter[str] = Counter()
    for p in places:
        city_id = p.get("cityId") or ""
        parts = city_id.split("-")
        if len(parts) >= 2 and parts[0] == "JP":
            pref_counts[parts[1]] += 1
    if not pref_counts:
        return None
    top_slug = pref_counts.most_common(1)[0][0]
    return JP_PREFECTURES.get(top_slug)


def derive_tag_candidates(anime: dict, places: list[dict]) -> list[dict[str, str]]:
    raw_candidates: list[tuple[str, str]] = [("애니메이션", "Anime")]

    studio_map = anime.get("studio")
    studios_ko = pick_localized_list(studio_map, ["kr", "en", "ja"])
    studios_en = pick_localized_list(studio_map, ["en", "kr", "ja"])
    if studios_ko:
        raw_candidates.append((studios_ko[0], studios_en[0] if studios_en else studios_ko[0]))

    pref = top_prefecture(places)
    if pref:
        raw_candidates.append(pref)

    if len(raw_candidates) < 3:
        raw_candidates.append(("성지순례", "Pilgrimage"))

    seen_ko: set[str] = set()
    out: list[dict[str, str]] = []
    for label_ko, label_en in raw_candidates:
        ko = truncate(label_ko.strip(), TAG_LABEL_MAX)
        en = truncate((label_en or label_ko).strip(), TAG_LABEL_MAX)
        if not ko or ko.lower() in seen_ko:
            continue
        seen_ko.add(ko.lower())
        out.append({"labelKo": ko, "labelEn": en})
        if len(out) >= 5:
            break
    return out


def build_summary(title: str, places: list[dict], spot_count: int) -> str:
    pref = top_prefecture(places)
    if pref:
        base = f"{title} 성지순례 장소 모음 ({pref[0]}, {spot_count}곳)"
    else:
        base = f"{title} 성지순례 장소 모음 ({spot_count}곳)"
    return truncate(base.strip(), SUMMARY_MAX)


def build_sunrei_json(
    anime_info: dict,
    locations: dict,
    *,
    summary: str | None = None,
    published: bool = False,
    source_id: str | None = None,
) -> dict:
    anime = anime_info.get("anime", {})
    title_map = anime.get("title") if isinstance(anime.get("title"), dict) else {}
    title = pick_localized(title_map, ["kr", "en", "ja"])
    title_ko = (title_map.get("kr") or "").strip() or None
    title_en = (title_map.get("en") or "").strip() or None
    synopsis = pick_localized(anime.get("synopsis"), ["kr", "en", "ja"]) or None
    slug = (anime.get("animeSlug") or anime.get("slug") or locations.get("slug") or "").strip()

    raw_places = locations.get("places", [])
    spots: list[dict] = []
    for place in raw_places:
        lat = place.get("latitude")
        lng = place.get("longitude")
        if not is_valid_coordinates(lat, lng):
            continue

        spot_title = (place.get("name") or "").strip() or pick_localized(
            {"kr": place.get("nameKr"), "en": place.get("nameEn"), "ja": place.get("nameJa")},
            ["kr", "en", "ja"],
        )
        if not spot_title:
            continue

        raw_category = place.get("category")
        if raw_category is None:
            category = "OTHER"
        else:
            category = str(raw_category).strip().upper()
            if category not in VALID_PLACE_CATEGORIES:
                raise ValueError(
                    f"Unsupported PlaceCategory {raw_category!r} for place {spot_title!r}; "
                    f"expected one of {sorted(VALID_PLACE_CATEGORIES)}"
                )

        ep = place.get("ep")
        ep_type = place.get("type")
        if ep and ep_type == "EP":
            context = f"{title} EP{ep} 등장 장소" if title else f"EP{ep} 등장 장소"
        else:
            context = f"{title} 등장 장소" if title else ""

        place_obj: dict = {
            "name": truncate(spot_title, PLACE_NAME_MAX),
            "address": truncate((place.get("address") or "").strip(), PLACE_ADDRESS_MAX),
            "latitude": lat,
            "longitude": lng,
            "category": category,
        }
        if place.get("googleMapsId"):
            place_obj["googleMapsId"] = place["googleMapsId"]

        spots.append({
            "title": truncate(spot_title, TITLE_MAX),
            "context": truncate(context, CONTEXT_MAX) if context else None,
            "sourceLink": None,
            "images": [],
            "tagIds": [],
            "place": place_obj,
        })

    link = f"{ANIME_SITE_BASE}/{slug}" if slug else None
    resolved_summary = truncate(summary.strip(), SUMMARY_MAX) if summary else build_summary(title, raw_places, len(spots))

    return {
        "sourceId": source_id,
        "published": published,
        "title": truncate(title, TITLE_MAX),
        "summary": resolved_summary,
        "description": synopsis,
        "link": link,
        "images": [],
        "spots": spots,
        "_source": {
            "type": "animepilgrimage",
            "slug": slug,
            "source": {
                "type": "ANIME",
                "name": truncate(title, TITLE_MAX),
                "nameKo": title_ko,
                "nameEn": title_en,
                "synopsis": synopsis,
                # animepilgrimage.com은 수집 원본이므로 공식 시청 링크(externalUrl)로 넣지 않는다.
                "externalUrl": None,
            },
            "tagCandidates": derive_tag_candidates(anime, raw_places),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--slug", required=True)
    parser.add_argument("--workspace", default=".claude/workspace/animepilgrimage")
    parser.add_argument("--summary", help="override the one-line Sunrei summary")
    parser.add_argument("--source-id", help="existing Source ID to bind directly")
    parser.add_argument("--publish", action="store_true", help="mark Sunrei as published (default: draft)")
    args = parser.parse_args()

    workspace = Path(args.workspace) / args.slug
    anime_info_path = workspace / "anime_info.json"
    locations_path = workspace / "locations.json"
    sunrei_path = workspace / "sunrei.json"

    anime_info = read_json(anime_info_path)
    if not isinstance(anime_info, dict):
        print(f"Error: missing or invalid {anime_info_path}", file=sys.stderr)
        return 1
    locations = read_json(locations_path)
    if not isinstance(locations, dict):
        print(f"Error: missing or invalid {locations_path}", file=sys.stderr)
        return 1

    sunrei = build_sunrei_json(
        anime_info,
        locations,
        summary=args.summary,
        published=args.publish,
        source_id=args.source_id,
    )
    write_json_atomic(sunrei_path, sunrei)
    print(
        f"wrote {sunrei_path} (title={sunrei['title']!r}, spots={len(sunrei['spots'])}, "
        f"tagCandidates={[t['labelKo'] for t in sunrei['_source']['tagCandidates']]})",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
