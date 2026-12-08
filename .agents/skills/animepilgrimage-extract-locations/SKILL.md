---
name: animepilgrimage-extract-locations
description: This skill should be used when the user asks to "extract locations from animepilgrimage", "geocode anime places", or wants to continue the AnimePilgrimage-to-Sunrei workflow after fetching info.
---

# Extract Locations from AnimePilgrimage Data

Step 2 of the AnimePilgrimage-to-Sunrei workflow. Reverse-geocodes each place's lat/lng (already provided by AnimePilgrimage) into an address + Google Maps Place ID, then assembles a v2 `sunrei.json` for `/create-sunrei`.

Unlike YouTube, locations do not need to be discovered from video transcripts — they are already in the source data with coordinates. This step enriches them with addresses and `googleMapsId` so the Sunrei API can dedupe places across works.

## Prerequisites

- `.claude/workspace/animepilgrimage/{slug}/anime_info.json` must exist (created by `/animepilgrimage-fetch-info`).
- `GOOGLE_MAPS_API_KEY` in the environment or `.claude/.env`. If missing, ask the user to set it.

## Steps

### 1. Reverse-Geocode Each Place

```bash
python3 .claude/scripts/animepilgrimage/reverse_geocode.py \
  --in  .claude/workspace/animepilgrimage/{slug}/anime_info.json \
  --out .claude/workspace/animepilgrimage/{slug}/locations.json
```

Behavior:
- Calls `GET https://maps.googleapis.com/maps/api/geocode/json?latlng={lat},{lng}&language={language}&key={GOOGLE_MAPS_API_KEY}` (default `language=ko`).
- Picks `results[0]` → `formatted_address` and `place_id`.
- Caches results atomically at `.claude/workspace/animepilgrimage/_geocode_cache.json` keyed by `"{lat:.6f},{lng:.6f}"` (with `:{language}` suffix for non-Korean lookups). Repeat places (Tokyo Station, etc.) across slugs reuse the cache and skip API calls.
- Skips places with missing or out-of-range coordinates (`latitude` outside `[-90, 90]` or `longitude` outside `[-180, 180]`).
- On `ZERO_RESULTS`, falls back to a synthesized address from `cityId` (e.g. `JP-gifu-gifu` → `기후현 Gifu, 일본`) and leaves `googleMapsId` null.

### 2. Review Cache & Fallback Stats

The helper prints to stderr:

```
wrote .claude/workspace/animepilgrimage/{slug}/locations.json (places=58, cache_hits=12, api_calls=46, cityId_fallbacks=2, skipped_invalid=0)
```

If `cityId_fallbacks` is non-zero, surface the affected places to the user — Step 3 can still POST them (the server falls back to coordinate matching when `googleMapsId` is null), or the user may skip/fix them before continuing. Optionally set `category` (`RESTAURANT`, `CAFE`, `BAR`, `SHOP`, `STAY`, `SIGHTSEEING`, `PARK`, `TRANSPORT`, `OTHER`) on places in `locations.json`; omitted categories default to `OTHER`.

### 3. Assemble v2 `sunrei.json`

```bash
python3 .claude/scripts/animepilgrimage/assemble_sunrei.py \
  --slug {slug} [--summary "..."] [--source-id ID] [--publish]
```

This combines `anime_info.json` + `locations.json` into the v2 `CreateSunreiRequest` + `_source` shape consumed by `/create-sunrei`. The helper:

- Sets `sourceId = null` (unless `--source-id` is passed) and `published = false` (draft by default)
- Builds `title` (max 128), `summary` (1-line summary, max 200), and `description` (KR synopsis, fallback en → ja)
- Sets `link = "https://www.animepilgrimage.com/kr/anime/{slug}"` as the DB-level duplicate key
- Builds `spots[]` with KR-localized place names, episode-aware `context`, `sourceLink = null`, spot-level `tagIds = []`, and `place` with `category` (default `"OTHER"`)
- Adds the `_source` block:
  - `type: "animepilgrimage"`
  - `slug: "{slug}"`
  - `source`: `CreateSourceRequest` payload (`type: "ANIME"`, `name`, `nameKo`, `nameEn`, `synopsis`, `externalUrl: null`)
  - `tagCandidates`: bilingual `[{"labelKo": ..., "labelEn": ...}, ...]` derived from `애니메이션/Anime`, studio, and top prefecture

Output is written atomically to `.claude/workspace/animepilgrimage/{slug}/sunrei.json`.

### 4. Output Formats

`sunrei.json` (consumed by `/create-sunrei`):

```json
{
  "sourceId": null,
  "published": false,
  "title": "소시민 시리즈",
  "summary": "소시민 시리즈 성지순례 장소 모음 (기후현, 58곳)",
  "description": "...",
  "link": "https://www.animepilgrimage.com/kr/anime/shoshimin",
  "images": [],
  "spots": [
    {
      "title": "이시구레 커피",
      "context": "소시민 시리즈 EP7 등장 장소",
      "sourceLink": null,
      "images": [],
      "tagIds": [],
      "place": {
        "name": "이시구레 커피",
        "address": "일본 〒500-8856 기후현 기후시 ...",
        "latitude": 35.41881,
        "longitude": 136.75917,
        "googleMapsId": "ChIJ...",
        "category": "OTHER"
      }
    }
  ],
  "_source": {
    "type": "animepilgrimage",
    "slug": "shoshimin",
    "source": {
      "type": "ANIME",
      "name": "소시민 시리즈",
      "nameKo": "소시민 시리즈",
      "nameEn": "Shoshimin Series",
      "synopsis": "...",
      "externalUrl": null
    },
    "tagCandidates": [
      {"labelKo": "애니메이션", "labelEn": "Anime"},
      {"labelKo": "라핀 트랙", "labelEn": "Lapin Track"},
      {"labelKo": "기후현", "labelEn": "Gifu"}
    ]
  }
}
```

### 5. Confirm

Tell the user how many places were geocoded (with cache-hit / fallback counts) and which bilingual tag candidates were derived. Ask whether to proceed to `/create-sunrei` (Step 3).
