"""Reusable run_workflow script: Phase 6 — Independent final review and audit.

Args:
    workspaces (list[str]): Workspace IDs or paths (first owns shared videos).
    video_ids (list[str]): Video IDs to process.
    run_id (str, optional): Run identifier stamped into 05-review.json.
    concurrency (int, optional): Concurrent worker limit (default: 5; avoids HTTP 429 quota bursts).
    model (str, optional): Gemini workflow model tier (default: "pro" — final independent audit against wrong pins/branches/omissions; see subagent-workflow.md).
    force (bool, optional): Re-review even when complete 05-review.json exists.
"""

import asyncio
import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    # Pre-injected by run_workflow runtime; declared for static analysis only.
    WORKSPACES: tuple[str, ...] = ()
    args: dict[str, Any] = {}

    def agent(*a: Any, **kw: Any) -> Any: ...
    def parallel(*a: Any, **kw: Any) -> Any: ...
    def phase(*a: Any, **kw: Any) -> Any: ...
    def log(*a: Any, **kw: Any) -> Any: ...

ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
WS_ROOT = ROOT / ".claude" / "workspace" / "youtube"
REVIEW_POLICY = ROOT / ".agents" / "skills" / "youtube-extract-locations" / "references" / "review-output.md"
GEO_POLICY = ROOT / ".agents" / "skills" / "youtube-extract-locations" / "references" / "geocoding-and-review.md"
EXTRACT_POLICY = ROOT / ".claude" / "scripts" / "youtube" / "prompts" / "extract_locations.md"

workspaces = args["workspaces"]
video_ids = args["video_ids"]
run_id = args.get("run_id", "workspace-run")
concurrency = int(args.get("concurrency", 5))
model_tier = args.get("model", "pro")
force = bool(args.get("force", False))


def resolve_ws(ws_id):
    p = Path(ws_id)
    return p if p.is_dir() else WS_ROOT / ws_id


def review_dir_for(vid):
    for ws_id in workspaces:
        cand = resolve_ws(ws_id) / "review" / vid
        if cand.is_dir() and not cand.is_symlink():
            return cand
    return resolve_ws(workspaces[0]) / "review" / vid


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "videoId": {"type": "string"},
        "status": {"type": "string"},
        "verifiedCount": {"type": "integer"},
        "heldCount": {"type": "integer"},
        "excludedCount": {"type": "integer"},
        "missedCount": {"type": "integer"},
        "note": {"type": "string"},
    },
    "required": ["videoId", "status", "verifiedCount", "heldCount", "excludedCount"],
}

sem = asyncio.Semaphore(concurrency)


async def review_one(vid):
    rev_dir = review_dir_for(vid)
    cand_path = rev_dir / "02-candidates.json"
    id_path = rev_dir / "03-identities.json"
    match_path = rev_dir / "04-matches.json"
    compact_path = rev_dir / "timeline_compact.txt"
    out_path = rev_dir / "05-review.json"

    if out_path.is_file() and not force:
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            if existing.get("status") == "complete" and existing.get("contentId") == vid:
                c = existing.get("counts") or {}
                return {
                    "videoId": vid,
                    "status": "cached",
                    "verifiedCount": c.get("verified", 0),
                    "heldCount": c.get("held", 0),
                    "excludedCount": c.get("excluded", 0),
                    "missedCount": len(existing.get("missedVenues") or []),
                    "note": "reused existing 05-review.json",
                }
        except Exception:
            pass

    c_sha = sha256_file(cand_path)
    i_sha = sha256_file(id_path)
    m_sha = sha256_file(match_path)
    p1_sha = sha256_file(REVIEW_POLICY)
    p2_sha = sha256_file(EXTRACT_POLICY)
    line_count = sum(1 for _ in compact_path.open(encoding="utf-8"))

    prompt = f"""You are the **Independent Final Reviewer** (Phase 6) for YouTube video `{vid}` (runId: `{run_id}`).
You are independent of the extractor, identity resolver, and map matcher. Audit critically!

READ:
1. `{REVIEW_POLICY}`, `{GEO_POLICY}`, and `{EXTRACT_POLICY}` (Section 5 Korean style rules)
2. `{cand_path}`, `{id_path}`, `{match_path}`
3. `{compact_path}` ({line_count} lines — check ALL lines in <=800-line windows to verify zero missed venues and exact timestamps/branches)

ALLOWED ACTIONS:
- Read files above, use `search_web` only when needed to verify a suspicious branch/closure/move conflict, and write ONLY `{out_path}` (`write_file`, `Overwrite: true`).
- Do NOT mutate Sunrei/DB records or edit upstream 01-04 files.

AUDIT CHECKLIST (every `candidateId` from `{cand_path}` MUST appear in `records[]`):
1. Omission check -> record any missed real visited venue in `missedVenues[]`.
2. Branch/premises check -> inspect `chosen` AND all `rawCandidates[]`. Promote harmless script/transliteration holds when address & venue identity match; reject/hold wrong branches, wrong cities, transit stops, bare buildings without verified fallback, or successor tenants.
3. Closure check -> set `isClosed: true` only for confirmed permanent closures (`CLOSED_TEMPORARILY` is not permanent closure).
4. Same-video duplicate check -> merge duplicates onto earliest verified scene (`decision: "excluded"`, `mergedInto: "<primaryCandidateId>"`).
5. Scene time & link check -> `sceneStartSeconds` from timed speech/OCR only (`null` -> whole-video link; genuine 0s -> `&t=0`).
6. Public name, category (`CAFE/RESTAURANT/BAR/SHOP/STAY/SIGHTSEEING/PARK/TRANSPORT/OTHER`), and Korean style check -> eliminate `위치한`/`위치해`/`자리한`/`자리해`/`제공한다`/`제공하며`/`선사한다`/`선사하며`/`자랑한다`/`자랑하며`/`기능한다`, inline timestamps, and meta notes.

REQUIRED JSON SCHEMA for `{out_path}`:
```json
{{
  "schemaVersion": 1,
  "runId": "{run_id}",
  "contentId": "{vid}",
  "stage": "final_review",
  "status": "complete",
  "inputRefs": [
    {{"path": "{cand_path}", "sha256": "{c_sha}"}},
    {{"path": "{id_path}", "sha256": "{i_sha}"}},
    {{"path": "{match_path}", "sha256": "{m_sha}"}}
  ],
  "policyRefs": [
    {{"path": "{REVIEW_POLICY}", "sha256": "{p1_sha}"}},
    {{"path": "{EXTRACT_POLICY}", "sha256": "{p2_sha}"}}
  ],
  "concept": "최종 검수된 영상 컨셉",
  "missedVenues": [],
  "batchNotes": "전체 타임라인 대조 및 핵심 검수 결과 요약",
  "records": [
    {{
      "candidateId": "C-...",
      "decision": "verified|held|excluded",
      "identityRevision": "from 03-identities.json",
      "matchDecision": "accepted|held|rejected|skipped",
      "publicName": "한국어 공개 상호명",
      "category": "CAFE",
      "isClosed": false,
      "googleDisplayName": "Google 원본 displayName (미매칭 시 null)",
      "googleMapsId": "ChIJ... (verified일 때 필수, 아니면 null)",
      "googleMapsUri": "https://maps.google.com/... (없으면 null)",
      "verifiedAddress": "검증된 주소",
      "googleAddress": "Google 원본 formattedAddress",
      "latitude": 35.0,
      "longitude": 139.0,
      "types": ["cafe"],
      "businessStatus": "OPERATIONAL",
      "sceneStartSeconds": 123,
      "videoUrlWithTimestamp": "https://www.youtube.com/watch?v={vid}&t=123",
      "publicContext": "최종 다듬은 자연스러운 한국어 공개 소개",
      "mergedInto": null,
      "holdReason": null,
      "excludeReason": null,
      "styleViolationsFound": [],
      "auditNotes": "검수 근거"
    }}
  ],
  "issues": [],
  "counts": {{"total": 0, "verified": 0, "held": 0, "excluded": 0}},
  "nextAction": "export_for_user_approval"
}}
```
Set `counts` accurately, write `{out_path}`, and call `finish`.
"""

    async with sem:
        res = await agent(prompt, schema=RESULT_SCHEMA, role=f"Phase6 Review {vid}", model=model_tier)
        log(f"[Phase6:{model_tier}] {vid}: verified={res.get('verifiedCount')} held={res.get('heldCount')} excluded={res.get('excludedCount')} missed={res.get('missedCount', 0)}")
        return res


phase(f"Phase 6: Independent Final Review (model={model_tier}, concurrency={concurrency})")
results = await parallel(video_ids, review_one)
print(json.dumps({"total": len(results), "model": model_tier, "results": results}, ensure_ascii=False, indent=2))
