"""
Source-agnostic Step 3: read a v2 sunrei.json, resolve/create Source and bilingual
spot tags, POST to /admin/sunreis (draft by default), and verify duplicate links
against the server DB (stdlib only).

Usage:
    # Dry run: resolve existing Source/Tags + write payload.json (no POSTs)
    python3 .claude/scripts/sunrei/create.py \\
        --workspace .claude/workspace/animepilgrimage/shoshimin \\
        --dry-run

    # Live (local default: http://localhost:3030; use --prod for production):
    python3 .claude/scripts/sunrei/create.py \\
        --workspace .claude/workspace/animepilgrimage/shoshimin [--prod] [--publish]

Workspace contract:
    {workspace}/sunrei.json   (input — v2 CreateSunreiRequest + _source block)

Outputs:
    {workspace}/payload.json  (finalized CreateSunreiRequest payload)
    {workspace}/result.json   (live mode only — sunreiId, sourceId, spotIds, tags)

`_source` block:
    {
      "type": "animepilgrimage" | ...,
      "slug": "shoshimin",
      "source": {
        "type": "ANIME" | "TV" | "YOUTUBE" | "INSTAGRAM" | "OTHER",
        "name": "...",
        "nameKo": "..." | null,
        "nameEn": "..." | null,
        "synopsis": "..." | null,
        "externalUrl": "..." | null
      },
      "tagCandidates": [
        {"labelKo": "애니메이션", "labelEn": "Anime"},
        "성지순례"
      ]
    }
"""

import argparse
import copy
import json
import math
import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common.admin_api import AdminApiClient, CollectionApiError, server_url  # noqa: E402
from common.atomic_io import read_json, write_json_atomic  # noqa: E402
from common.sops import admin_token  # noqa: E402

TITLE_MAX = 128
TAG_LABEL_MAX = 64

VALID_SOURCE_TYPES = frozenset({"YOUTUBE", "INSTAGRAM", "TV", "ANIME", "OTHER"})
VALID_PLACE_CATEGORIES = frozenset({
    "RESTAURANT",
    "CAFE",
    "BAR",
    "SHOP",
    "STAY",
    "SIGHTSEEING",
    "PARK",
    "TRANSPORT",
    "OTHER",
})


class SunreiAdminClient(AdminApiClient):
    """Thin Admin API wrapper for Source, Tag, and Sunrei endpoints."""

    def list_sources(self, q: str | None = None) -> list[dict]:
        return self._paged("/admin/sources", query={"q": q} if q else None)

    def create_source(self, payload: dict) -> dict:
        return self.request("POST", "/admin/sources", body=payload)

    def list_tags(self) -> list[dict]:
        return self._paged("/admin/tags")

    def create_tag(self, label_ko: str, label_en: str, description: str | None = None) -> dict:
        body: dict = {"labelKo": label_ko, "labelEn": label_en}
        if description is not None:
            body["description"] = description
        return self.request("POST", "/admin/tags", body=body)

    def list_sunreis(self, source_id: str | None = None) -> list[dict]:
        return self._paged("/admin/sunreis", query={"sourceId": source_id} if source_id else None)

    def create_sunrei(self, payload: dict) -> dict:
        return self.request("POST", "/admin/sunreis", body=payload)


def _is_valid_coords(lat, lng) -> bool:
    if isinstance(lat, bool) or isinstance(lng, bool):
        return False
    if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
        return False
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0


def _source_names(spec: dict) -> set[str]:
    return {
        v.strip().lower()
        for k in ("name", "nameKo", "nameEn")
        if isinstance((v := spec.get(k)), str) and v.strip()
    }


def resolve_source(
    client,
    source_spec: dict,
    *,
    create_missing: bool = False,
) -> tuple[str | None, str]:
    """Find an existing Source of the same type or optionally create it."""
    if not isinstance(source_spec, dict):
        raise ValueError("Missing _source.source specification and no sourceId provided")
    source_type = (source_spec.get("type") or "").strip().upper()
    if source_type not in VALID_SOURCE_TYPES:
        raise ValueError(f"Unsupported SourceType {source_type!r}; expected one of {sorted(VALID_SOURCE_TYPES)}")
    name = (source_spec.get("name") or "").strip()
    if not name:
        raise ValueError("_source.source.name must not be empty")

    queries = list(dict.fromkeys(
        v.strip()
        for k in ("name", "nameKo", "nameEn")
        if isinstance((v := source_spec.get(k)), str) and v.strip()
    ))
    candidates_by_id: dict[str, dict] = {}
    for q in queries:
        for row in client.list_sources(q=q):
            if row.get("type") == source_type and row.get("id"):
                candidates_by_id[row["id"]] = row

    wanted_url = (source_spec.get("externalUrl") or "").strip()
    if wanted_url:
        for row in candidates_by_id.values():
            if (row.get("externalUrl") or "").strip() == wanted_url:
                return row["id"], "reused"

    wanted_names = _source_names(source_spec)
    for row in candidates_by_id.values():
        if wanted_names & _source_names(row):
            return row["id"], "reused"

    if not create_missing:
        return None, "will_create"

    payload: dict = {
        "type": source_type,
        "name": name,
        "nameKo": (source_spec.get("nameKo") or "").strip() or None,
        "nameEn": (source_spec.get("nameEn") or "").strip() or None,
        "synopsis": (source_spec.get("synopsis") or "").strip() or None,
        "externalUrl": wanted_url or None,
    }
    if source_spec.get("posterImage") is not None:
        payload["posterImage"] = source_spec["posterImage"]

    created = client.create_source(payload)
    if not isinstance(created, dict) or not created.get("id"):
        raise RuntimeError(f"POST /admin/sources returned unexpected response: {created}")
    return created["id"], "created"


def normalize_tag_candidate(raw) -> tuple[str, str] | None:
    """Normalize a tag candidate (string or {labelKo, labelEn}) into (labelKo, labelEn)."""
    if isinstance(raw, str):
        ko = raw.strip()
        en = ko
    elif isinstance(raw, dict):
        ko = (raw.get("labelKo") or raw.get("name") or "").strip()
        en = (raw.get("labelEn") or ko).strip()
        if not ko and en:
            ko = en
    else:
        raise ValueError(f"Invalid tag candidate: {raw!r}")

    if not ko:
        return None
    return ko[:TAG_LABEL_MAX], (en or ko)[:TAG_LABEL_MAX]


def resolve_tags(
    client,
    candidates: list,
    *,
    create_missing: bool = False,
) -> tuple[list[str], list[dict], list[dict], list[dict]]:
    """Match bilingual tag candidates against /admin/tags; optionally create misses.

    Returns (tag_ids, matched, created, to_create).
    """
    existing = client.list_tags() if client is not None else []
    by_ko: dict[str, dict] = {}
    by_en: dict[str, dict] = {}
    for tag in existing:
        ko = (tag.get("labelKo") or "").strip().lower()
        en = (tag.get("labelEn") or "").strip().lower()
        if ko:
            by_ko[ko] = tag
        if en:
            by_en[en] = tag

    tag_ids: list[str] = []
    matched: list[dict] = []
    created: list[dict] = []
    to_create: list[dict] = []
    seen_ids: set[str] = set()
    seen_create_ko: set[str] = set()

    for raw in candidates:
        normalized = normalize_tag_candidate(raw)
        if normalized is None:
            continue
        ko, en = normalized
        existing_tag = by_ko.get(ko.lower()) or by_en.get(en.lower())
        if existing_tag:
            tid = existing_tag["id"]
            if tid not in seen_ids:
                tag_ids.append(tid)
                matched.append({
                    "id": tid,
                    "labelKo": existing_tag.get("labelKo"),
                    "labelEn": existing_tag.get("labelEn"),
                })
                seen_ids.add(tid)
            continue

        if not create_missing:
            if ko.lower() not in seen_create_ko:
                to_create.append({"labelKo": ko, "labelEn": en})
                seen_create_ko.add(ko.lower())
            continue

        new_tag = client.create_tag(ko, en)
        tid = new_tag["id"]
        if tid not in seen_ids:
            tag_ids.append(tid)
            created.append({
                "id": tid,
                "labelKo": new_tag.get("labelKo", ko),
                "labelEn": new_tag.get("labelEn", en),
            })
            seen_ids.add(tid)
            by_ko[(new_tag.get("labelKo") or ko).strip().lower()] = new_tag
            by_en[(new_tag.get("labelEn") or en).strip().lower()] = new_tag

    return tag_ids, matched, created, to_create


def find_existing_sunrei_by_link(client, source_id: str | None, link: str | None) -> str | None:
    if not source_id or not link or client is None:
        return None
    for row in client.list_sunreis(source_id=source_id):
        if row.get("link") == link:
            return row.get("id")
    return None


def validate_and_finalize_payload(
    raw_sunrei: dict,
    *,
    source_id: str | None,
    spot_tag_ids: list[str],
    publish_override: bool = False,
) -> dict:
    """Validate v2 CreateSunreiRequest invariants and attach resolved tagIds to each spot."""
    payload = copy.deepcopy(raw_sunrei)
    payload.pop("_source", None)

    if "tagIds" in payload:
        raise ValueError("Legacy top-level 'tagIds' is not supported in v2; tags belong on each spot")

    title = (payload.get("title") or "").strip()
    if not title:
        raise ValueError("Sunrei title must not be empty")
    if len(title) > TITLE_MAX:
        raise ValueError(f"Sunrei title exceeds {TITLE_MAX} characters")

    payload["title"] = title
    payload["sourceId"] = source_id
    payload["published"] = bool(publish_override or payload.get("published", False))
    payload.setdefault("images", [])

    finalized_spots: list[dict] = []
    for idx, spot in enumerate(payload.get("spots") or []):
        if "youtubeLink" in spot:
            raise ValueError(f"Spot[{idx}] uses removed field 'youtubeLink'; use 'sourceLink' instead")
        if "description" in spot and "context" not in spot:
            raise ValueError(f"Spot[{idx}] uses legacy field 'description'; use 'context' instead")

        spot_title = (spot.get("title") or "").strip()
        if not spot_title:
            raise ValueError(f"Spot[{idx}].title must not be empty")
        if len(spot_title) > TITLE_MAX:
            raise ValueError(f"Spot[{idx}].title exceeds {TITLE_MAX} characters")

        place = spot.get("place")
        if not isinstance(place, dict):
            raise ValueError(f"Spot[{idx}].place is required")
        if not _is_valid_coords(place.get("latitude"), place.get("longitude")):
            raise ValueError(
                f"Spot[{idx}].place coordinates out of bounds: ({place.get('latitude')}, {place.get('longitude')})"
            )
        raw_category = place.get("category")
        category = "OTHER" if raw_category is None else str(raw_category).strip().upper()
        if category not in VALID_PLACE_CATEGORIES:
            raise ValueError(
                f"Spot[{idx}].place.category={raw_category!r} is invalid; expected {sorted(VALID_PLACE_CATEGORIES)}"
            )

        place_clean = dict(place)
        place_clean["category"] = category

        merged_tags = list(dict.fromkeys([*(spot.get("tagIds") or []), *spot_tag_ids]))
        spot_clean = {
            "title": spot_title,
            "context": spot.get("context"),
            "sourceLink": spot.get("sourceLink"),
            "images": spot.get("images") or [],
            "tagIds": merged_tags,
            "place": place_clean,
        }
        if spot.get("tagLabels"):
            spot_clean["tagLabels"] = spot["tagLabels"]
        finalized_spots.append(spot_clean)

    payload["spots"] = finalized_spots
    return payload


def run_create(
    workspace: Path,
    *,
    client,
    dry_run: bool = False,
    source_id_override: str | None = None,
    publish_override: bool = False,
) -> tuple[int, dict]:
    sunrei_path = workspace / "sunrei.json"
    payload_path = workspace / "payload.json"
    result_path = workspace / "result.json"

    raw_sunrei = read_json(sunrei_path)
    if not isinstance(raw_sunrei, dict):
        return 1, {"status": "error", "message": f"missing or invalid {sunrei_path}"}

    source_meta = raw_sunrei.get("_source") or {}
    source_spec = source_meta.get("source")
    tag_candidates = source_meta.get("tagCandidates") or []

    # 서버에 쓰기 전에 로컬 스키마 불변식부터 검증한다.
    validate_and_finalize_payload(
        raw_sunrei,
        source_id=source_id_override or raw_sunrei.get("sourceId"),
        spot_tag_ids=[],
        publish_override=publish_override,
    )

    explicit_source_id = source_id_override or raw_sunrei.get("sourceId")
    if explicit_source_id:
        source_id: str | None = explicit_source_id
        source_action = "provided"
    elif client is None:
        source_id = None
        source_action = "will_create"
    else:
        source_id, source_action = resolve_source(client, source_spec, create_missing=False)

    # 이미 같은 link의 Sunrei가 있으면 태그나 Source를 추가로 만들지 않고 바로 중단한다.
    existing_sunrei_id = find_existing_sunrei_by_link(client, source_id, raw_sunrei.get("link"))
    if existing_sunrei_id and not dry_run:
        return 2, {"status": "conflict", "existingId": existing_sunrei_id}

    if not dry_run and not source_id:
        source_id, source_action = resolve_source(client, source_spec, create_missing=True)

    tag_ids, matched, created, to_create = resolve_tags(
        client,
        tag_candidates,
        create_missing=not dry_run,
    )

    payload = validate_and_finalize_payload(
        raw_sunrei,
        source_id=source_id,
        spot_tag_ids=tag_ids,
        publish_override=publish_override,
    )
    write_json_atomic(payload_path, payload)

    if dry_run:
        summary = {
            "sourceId": source_id,
            "sourceAction": source_action,
            "existingSunreiId": existing_sunrei_id,
            "published": payload["published"],
            "title": payload["title"],
            "summary": payload.get("summary"),
            "link": payload.get("link"),
            "spotCount": len(payload["spots"]),
            "spotTagIds": tag_ids,
            "matchedTags": matched,
            "willCreateTags": to_create,
            "sampleSpots": [
                {
                    "name": s["place"]["name"],
                    "address": s["place"].get("address"),
                    "category": s["place"].get("category"),
                    "googleMapsId": s["place"].get("googleMapsId"),
                }
                for s in payload["spots"][:3]
            ],
        }
        return 0, summary

    try:
        body = client.create_sunrei(payload)
    except CollectionApiError as err:
        if err.status == 409:
            existing_id = err.body.get("existingId") if isinstance(err.body, dict) else None
            return 2, {"status": "conflict", "existingId": existing_id, "body": err.body}
        return 3, {"status": "error", "code": err.status, "body": err.body}

    sunrei_id = body.get("id")
    spot_ids = [s.get("id") for s in body.get("spots", [])]
    result = {
        "sunreiId": sunrei_id,
        "sourceId": source_id,
        "sourceAction": source_action,
        "title": body.get("title"),
        "published": body.get("publishedAt") is not None,
        "spotCount": len(spot_ids),
        "spotIds": spot_ids,
        "matchedTags": matched,
        "createdTags": created,
    }
    write_json_atomic(result_path, result)
    return 0, result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, help="path containing sunrei.json")
    parser.add_argument("--prod", action="store_true", help="target production server")
    parser.add_argument("--server", help="explicit server URL override (default: local or --prod)")
    parser.add_argument("--source-id", help="existing Source ID to use instead of resolving _source.source")
    parser.add_argument("--publish", action="store_true", help="publish Sunrei immediately (default: draft)")
    parser.add_argument("--dry-run", action="store_true", help="preview without mutating server state")
    args = parser.parse_args()

    base_url = args.server or server_url(args.prod)
    token = admin_token()
    if not token and not args.dry_run:
        print(
            "Error: could not obtain an admin token. Check SOPS + GCP KMS decrypt access "
            "(gcloud auth application-default login) or export SUNREI_ADMIN_TOKEN "
            "(see .claude/scripts/auth/mint_token.py).",
            file=sys.stderr,
        )
        return 1

    client = SunreiAdminClient(base_url=base_url, token_provider=lambda: token) if token else None
    if client is None and args.dry_run:
        print(
            "Note: no admin token; dry-run will preview locally without contacting the server.",
            file=sys.stderr,
        )

    code, output = run_create(
        Path(args.workspace),
        client=client,
        dry_run=args.dry_run,
        source_id_override=args.source_id,
        publish_override=args.publish,
    )
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
