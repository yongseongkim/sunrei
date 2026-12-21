"""Reusable run_workflow script: Phase 4 — Identity resolution (web research + identity gate).

Args:
    workspaces (list[str]): Workspace IDs or paths (first owns shared videos).
    video_ids (list[str]): Video IDs to process.
    run_id (str, optional): Run identifier stamped into 03-identities.json.
    concurrency (int, optional): Concurrent worker limit (default: 5; avoids HTTP 429 quota bursts).
    model (str, optional): Gemini workflow model tier (default: "pro" — multi-hop web verification for branches/closures/moves needs stronger reasoning; see subagent-workflow.md).
    force (bool, optional): Re-resolve even when complete 03-identities.json exists.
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
ID_POLICY = ROOT / ".agents" / "skills" / "youtube-extract-locations" / "references" / "identity-resolution.md"
HIST_POLICY = ROOT / ".agents" / "skills" / "youtube-extract-locations" / "references" / "visual-and-historical-review.md"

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
        "readyCount": {"type": "integer"},
        "heldCount": {"type": "integer"},
        "excludedCount": {"type": "integer"},
        "note": {"type": "string"},
    },
    "required": ["videoId", "status", "readyCount", "heldCount", "excludedCount"],
}

sem = asyncio.Semaphore(concurrency)


async def resolve_one(vid):
    rev_dir = review_dir_for(vid)
    cand_path = rev_dir / "02-candidates.json"
    compact_path = rev_dir / "timeline_compact.txt"
    out_path = rev_dir / "03-identities.json"

    if out_path.is_file() and not force:
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            if existing.get("status") == "complete" and existing.get("contentId") == vid:
                c = existing.get("counts") or {}
                return {
                    "videoId": vid,
                    "status": "cached",
                    "readyCount": c.get("ready", 0),
                    "heldCount": c.get("held", 0),
                    "excludedCount": c.get("excluded", 0),
                    "note": "reused existing 03-identities.json",
                }
        except Exception:
            pass

    cand = json.loads(cand_path.read_text(encoding="utf-8"))
    recs = cand.get("records") or []
    cand_sha = sha256_file(cand_path)
    pol_sha = sha256_file(ID_POLICY)

    if not recs:
        empty = {
            "schemaVersion": 1,
            "runId": run_id,
            "contentId": vid,
            "stage": "identity",
            "status": "complete",
            "inputRefs": [{"path": str(cand_path), "sha256": cand_sha}],
            "policyRefs": [{"path": str(ID_POLICY), "sha256": pol_sha}],
            "records": [],
            "issues": [],
            "counts": {"total": 0, "ready": 0, "held": 0, "excluded": 0},
            "nextAction": "map_match",
        }
        out_path.write_text(json.dumps(empty, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"videoId": vid, "status": "empty", "readyCount": 0, "heldCount": 0, "excludedCount": 0, "note": "no candidates"}

    prompt = f"""You are the **Identity Resolver** (Phase 4) for YouTube video `{vid}` (runId: `{run_id}`).

STRICT ROLE BOUNDARIES:
- Read ONLY: `{ID_POLICY}`, `{HIST_POLICY}`, `{cand_path}` ({len(recs)} candidate records), and `{compact_path}` (if needed around a candidate).
- Use `search_web` to verify exact venue names, native spellings, branches, addresses, relocations, or permanent closures (keeping URLs and dates in `researchRefs`).
- Do NOT run Google Places Text Search (`geocode.py` or Places API), do NOT mutate DB/Sunrei records, do NOT guess missing branches when multiple branches are plausible.
- Write ONLY ONE file: `{out_path}` using `write_file` (`Overwrite: true`).

IDENTITY GATE (every `candidateId` from `{cand_path}` MUST appear in `records[]`):
1. Evidenced business/building name + confirmed native spelling / aliases.
2. Exact filmed premises/branch distinguished from competing branches.
3. Closure/relocation check via dated sources without substituting successor tenants or unrelated branches.
4. Decisions: `"ready"` (with `lookupTarget.query` and `fallbackQuery`), `"held"` (with `missingFact`, `lookupTarget: null`), or `"excluded"` (with `excludeReason`, `lookupTarget: null`).

REQUIRED JSON SCHEMA for `{out_path}`:
```json
{{
  "schemaVersion": 1,
  "runId": "{run_id}",
  "contentId": "{vid}",
  "stage": "identity",
  "status": "complete",
  "inputRefs": [{{"path": "{cand_path}", "sha256": "{cand_sha}"}}],
  "policyRefs": [{{"path": "{ID_POLICY}", "sha256": "{pol_sha}"}}],
  "records": [
    {{
      "candidateId": "C-...",
      "decision": "ready|held|excluded",
      "category": "CAFE|RESTAURANT|BAR|SHOP|STAY|SIGHTSEEING|PARK|TRANSPORT|OTHER",
      "resolvedName": "공개 표시용 한국어 상호명",
      "nativeName": "원어 공식 상호명 (없으면 null)",
      "aliases": ["확정된 별칭/표기들"],
      "premises": {{"area": "지역", "address": "주소 또는 null", "branch": "지점명 또는 null", "mapsLink": "링크 또는 null"}},
      "closedOrMovedNote": "폐업/이전 사실 및 날짜 (없으면 null)",
      "isClosedVerified": false,
      "researchRefs": [{{"url": "https://...", "date": "YYYY-MM-DD or unknown", "claim": "확인 사실"}}],
      "missingFact": null,
      "excludeReason": null,
      "lookupTarget": {{
        "name": "공개 표시용 상호명",
        "nativeName": "원어 공식 상호명",
        "aliases": ["별칭들"],
        "area": "도시/지역",
        "address": "주소 또는 null",
        "branch": "지점명 또는 null",
        "mapsLink": "링크 또는 null",
        "query": "가장 정확한 Google Places 검색어",
        "fallbackQuery": "보조 검색어"
      }},
      "identityRevision": "placeholder"
    }}
  ],
  "issues": [],
  "counts": {{"total": 0, "ready": 0, "held": 0, "excluded": 0}},
  "nextAction": "map_match"
}}
```
Set `counts` accurately, write `{out_path}`, and call `finish`.
"""

    async with sem:
        res = await agent(prompt, schema=RESULT_SCHEMA, role=f"Phase4 Identity {vid}", model=model_tier)
        data = json.loads(out_path.read_text(encoding="utf-8"))
        for r in data.get("records") or []:
            key_obj = {
                "candidateId": r.get("candidateId"),
                "decision": r.get("decision"),
                "resolvedName": r.get("resolvedName"),
                "nativeName": r.get("nativeName"),
                "premises": r.get("premises"),
                "lookupTarget": r.get("lookupTarget"),
                "isClosedVerified": r.get("isClosedVerified"),
            }
            r["identityRevision"] = hashlib.sha256(
                json.dumps(key_obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log(f"[Phase4:{model_tier}] {vid}: ready={res.get('readyCount')} held={res.get('heldCount')} excluded={res.get('excludedCount')}")
        return res


phase(f"Phase 4: Resolve Identities (model={model_tier}, concurrency={concurrency})")
results = await parallel(video_ids, resolve_one)
print(json.dumps({"total": len(results), "model": model_tier, "results": results}, ensure_ascii=False, indent=2))
