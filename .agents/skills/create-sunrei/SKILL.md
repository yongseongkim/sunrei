---
name: create-sunrei
description: This skill should be used when the user asks to "create a sunrei", "save to sunrei", "post sunrei", or wants to finalize a sunrei.json-based pipeline (such as animepilgrimage-to-sunrei) after Step 2 has produced a v2 sunrei.json.
---

# Create Sunrei from `sunrei.json` (v2 Admin API)

Step 3 for file-based source-to-Sunrei pipelines (e.g. `animepilgrimage-to-sunrei`). Reads a v2 `sunrei.json` (`CreateSunreiRequest` + `_source` block), resolves or creates the `Source`, matches or creates bilingual spot tags (`labelKo`/`labelEn`), checks for duplicate `Sunrei.link` in the DB, and POSTs to `/admin/sunreis` as a draft by default.

*(Note: YouTube and Instagram pipelines use their own DB-backed skills `youtube-create-sunrei` and `instagram-to-sunrei` via `/admin/youtube/*` and `/admin/instagram/*`.)*

## Prerequisites

- `{workspace}/sunrei.json` exists in v2 format, written by Step 2.
- A reachable `sunrei-server`: `http://localhost:3030` by default, or production (`https://sunrei-api.yongseongkimm.com`) with `--prod`.
- Admin JWT auth is resolved automatically by `common/sops.py`:
  1. `SUNREI_ADMIN_TOKEN` environment variable or `.claude/.env` (if present and not expired)
  2. Otherwise minted locally via `.claude/scripts/auth/mint_token.py` using SOPS + GCP KMS (`gcloud auth application-default login` if decryption fails).

## Input Shape (`{workspace}/sunrei.json`)

```json
{
  "sourceId": null,
  "published": false,
  "title": "...",
  "summary": "...",
  "description": "...",
  "link": "https://www.animepilgrimage.com/kr/anime/shoshimin",
  "images": [],
  "spots": [
    {
      "title": "...",
      "context": "...",
      "sourceLink": null,
      "images": [],
      "tagIds": [],
      "place": {
        "name": "...",
        "address": "...",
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
      "name": "...",
      "nameKo": "...",
      "nameEn": "...",
      "synopsis": "...",
      "externalUrl": null
    },
    "tagCandidates": [
      {"labelKo": "애니메이션", "labelEn": "Anime"},
      {"labelKo": "기후현", "labelEn": "Gifu"}
    ]
  }
}
```

- `_source` is consumed by the helper and stripped before POSTing.
- Tags belong on spots (`spots[].tagIds`), not on the top-level Sunrei object. Resolved `_source.tagCandidates` are merged into every spot's `tagIds` (preserving any spot-specific `tagIds`).
- Plain string tag candidates (e.g. `"성지순례"`) are also accepted and normalized to `labelKo = labelEn = value`, matching admin UI conventions.
- Legacy v1 fields (`youtubeLink`, top-level `tagIds`, spot `description` without `context`) are rejected before any server call.

## Steps

### 1. Select Target Server

Ask the user whether to target local (`http://localhost:3030`, default) or production (`--prod`, `https://sunrei-api.yongseongkimm.com`).

### 2. Dry-Run Preview

```bash
python3 .claude/scripts/sunrei/create.py \
  --workspace {workspace} \
  [--prod] \
  --dry-run
```

The helper (non-mutating — zero POST requests):
- Validates v2 schema invariants (title length, coordinate bounds, `PlaceCategory`)
- Checks `/admin/sources` to see whether `_source.source` will be `reused` or `will_create`
- Checks `/admin/sunreis?sourceId=...` if the Source exists to flag any duplicate `link`
- Fetches `/admin/tags` and matches `_source.tagCandidates` case-insensitively by `labelKo` or `labelEn`, reporting misses under `willCreateTags`
- Writes `{workspace}/payload.json` atomically and prints a JSON summary

Display this preview to the user.

### 3. User Confirmation

Ask the user to confirm before creating records. Confirm whether the Sunrei should remain a draft (default) or be published immediately (`--publish`).

### 4. Create (Live)

```bash
python3 .claude/scripts/sunrei/create.py \
  --workspace {workspace} \
  [--prod] \
  [--source-id ID] \
  [--publish]
```

The helper:
- Reuses an existing `Source` of matching `type` (by `externalUrl`, then case-insensitive `name`/`nameKo`/`nameEn`) or creates one via `POST /admin/sources`
- Pre-checks `GET /admin/sunreis?sourceId=...` for an existing active `link` — if found, exits with code `2` and `{"status": "conflict", "existingId": "..."}` without mutating tags or creating duplicates
- Resolves bilingual tags via `GET /admin/tags` and creates unmatched ones via `POST /admin/tags` (`{labelKo, labelEn}`)
- Attaches resolved `tagIds` to every spot and POSTs `/admin/sunreis`
- On HTTP 201: writes `{workspace}/result.json` atomically with `{sunreiId, sourceId, sourceAction, title, published, spotCount, spotIds, matchedTags, createdTags}`
- On HTTP 409: prints `existingId` and exits with code `2`
- On other HTTP error: prints response body and exits with code `3`

### 5. Finish

Report the Source ID, Sunrei ID, draft/published state, admin edit URL (`https://sunrei-admin.yongseongkimm.com/sunreis/{sunreiId}/edit` in production), spot count, and created tags. Ask if the user wants to keep or clean up the workspace files.

## Error Handling

- Auth failure (exit code 1): verify `gcloud auth application-default login` for SOPS KMS decrypt, or export a valid `SUNREI_ADMIN_TOKEN` via `python3 .claude/scripts/auth/mint_token.py`.
- Duplicate link (exit code 2): report `existingId` and ask whether to inspect/update the existing Sunrei in admin instead of creating a duplicate.
- HTTP 4xx/5xx (exit code 3): inspect the response body and `{workspace}/payload.json`, fix the workspace input, and re-run (safe to retry thanks to Source reuse and `Sunrei.link` uniqueness).
