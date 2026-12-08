---
name: animepilgrimage-to-sunrei
description: This skill should be used when the user asks to "convert animepilgrimage to sunrei", "create sunrei from animepilgrimage", "import animepilgrimage anime", or provides a slug/URL from animepilgrimage.com/kr.
---

# AnimePilgrimage to Sunrei — Full Workflow

Orchestrate the complete AnimePilgrimage-to-Sunrei pipeline with interactive checkpoints. This chains the 3 skills (`animepilgrimage-fetch-info` → `animepilgrimage-extract-locations` → `create-sunrei`) to create an `ANIME` Source, a draft Sunrei, and its SunreiSpots through the admin API.

## Usage

The user provides one or more anime slugs from `https://www.animepilgrimage.com/kr`, or asks to browse and select. Examples:

- `/animepilgrimage-to-sunrei` — interactive selection
- `/animepilgrimage-to-sunrei shoshimin`
- `/animepilgrimage-to-sunrei https://www.animepilgrimage.com/kr/anime/shoshimin`

## Workflow

### Step 1: Extract Info

Execute the `/animepilgrimage-fetch-info` skill.

- Load the anime list (cache-first from `scripts/animepilgrimage-anime-list.json`)
- Optionally filter to the Netflix Korea catalog
- Let the user multi-select one or more slugs
- For each selected slug, write `.claude/workspace/animepilgrimage/{slug}/anime_info.json` (anime metadata + places + KR synopsis)

Checkpoint: Confirm the selected slugs before proceeding.

### Step 2: Extract Locations

Execute the `/animepilgrimage-extract-locations` skill.

- Reverse-geocode each place's lat/lng into `address` + `googleMapsId` via Google Maps Geocoding API
- Reuse `.claude/workspace/animepilgrimage/_geocode_cache.json` across slugs to skip repeat API calls
- Fall back to a `cityId`-derived address when geocoding returns `ZERO_RESULTS`
- Assemble `.claude/workspace/animepilgrimage/{slug}/sunrei.json` (v2 `Source -> Sunrei -> SunreiSpot -> Place` payload + `_source` metadata)

Checkpoint: User reviews any `cityId`-fallback addresses (coarse/imprecise) and optional place categories before proceeding.

### Step 3: Create Sunrei

Execute `/create-sunrei` with `--workspace .claude/workspace/animepilgrimage/{slug}`.

- Auth is automatic via local SOPS JWT minting (`common/sops.py` / `.claude/scripts/auth/mint_token.py`); no login script or S3 registry is needed.
- Dry-run first (`--dry-run`) to preview the `ANIME` Source (reuse or create), bilingual spot tags (`labelKo`/`labelEn`), spot count, and draft payload.
- On user confirmation, run live (`[--prod]`) to reuse/create the `ANIME` Source, resolve/create bilingual spot tags, and POST `/admin/sunreis` as a draft (`published: false`, or `--publish` if the user explicitly asks to publish).
- Duplicate slugs are guarded in the DB via `Sunrei.link` (`https://www.animepilgrimage.com/kr/anime/{slug}`), returning exit code 2 (`existingId`) without duplicating records.
- Report the created Source ID, Sunrei ID, draft/published status, and spot count per slug.

## Error Handling

- If any step fails, inform the user and offer to retry that step.
- The user can exit at any checkpoint and resume later using the individual skills.
- All intermediate data is saved to `.claude/workspace/animepilgrimage/{slug}/` so progress is preserved.
- If the user has already completed some steps, skip them and continue from where they left off (check for existing JSON files).

## Resuming

If `.claude/workspace/animepilgrimage/{slug}/` already contains data from a previous run:

1. Check which JSON files exist (`anime_info.json`, `locations.json`, `sunrei.json`, `payload.json`, `result.json`).
2. Show the user what has already been done.
3. Ask whether to continue from where they left off or start fresh.
