"""Reusable run_workflow script: Phase 3 — Narrow text-only candidate extraction.

Args:
    workspaces (list[str]): Workspace IDs or paths (first owns shared videos).
    video_ids (list[str]): Video IDs to process.
    run_id (str, optional): Run identifier stamped into 02-candidates.json.
    concurrency (int, optional): Concurrent worker limit (default: 5; avoids HTTP 429 quota bursts).
    model (str, optional): Gemini workflow model tier (default: "flash" — text-only timeline extraction does not need high reasoning; see subagent-workflow.md).
    force (bool, optional): Re-extract even when complete 02-candidates.json exists.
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
EXTRACT_POLICY = ROOT / ".claude" / "scripts" / "youtube" / "prompts" / "extract_locations.md"

workspaces = args["workspaces"]
video_ids = args["video_ids"]
run_id = args.get("run_id", "workspace-run")
concurrency = int(args.get("concurrency", 5))
model_tier = args.get("model", "flash")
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
        "candidateCount": {"type": "integer"},
        "excludedCount": {"type": "integer"},
        "note": {"type": "string"},
    },
    "required": ["videoId", "status", "candidateCount"],
}

sem = asyncio.Semaphore(concurrency)


async def extract_one(vid):
    rev_dir = review_dir_for(vid)
    ev_path = rev_dir / "01-evidence.json"
    compact_path = rev_dir / "timeline_compact.txt"
    out_path = rev_dir / "02-candidates.json"

    if out_path.is_file() and not force:
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            if existing.get("status") == "complete" and existing.get("contentId") == vid:
                return {
                    "videoId": vid,
                    "status": "cached",
                    "candidateCount": len(existing.get("records") or []),
                    "excludedCount": len(existing.get("excludedMentions") or []),
                    "note": "reused existing 02-candidates.json",
                }
        except Exception:
            pass

    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    if ev.get("membersOnly"):
        skipped = {
            "schemaVersion": 1,
            "runId": run_id,
            "contentId": vid,
            "stage": "candidates",
            "status": "complete",
            "inputRefs": [{"path": str(ev_path), "sha256": sha256_file(ev_path)}],
            "policyRefs": [{"path": str(EXTRACT_POLICY), "sha256": sha256_file(EXTRACT_POLICY)}],
            "concept": "멤버십 전용 영상 (수집 제외)",
            "geographicScope": "",
            "coverageNotes": "members-only video skipped per policy",
            "records": [],
            "excludedMentions": [],
            "issues": ["members_only_skipped"],
            "counts": {"candidates": 0, "excluded": 0},
            "nextAction": "skip_members_only",
        }
        out_path.write_text(json.dumps(skipped, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"videoId": vid, "status": "members_only", "candidateCount": 0, "excludedCount": 0, "note": "skipped"}

    ev_sha = sha256_file(ev_path)
    pol_sha = sha256_file(EXTRACT_POLICY)
    line_count = sum(1 for _ in compact_path.open(encoding="utf-8"))

    prompt = f"""You are the **Candidate Extractor** (Phase 3) for YouTube video `{vid}` (runId: `{run_id}`).

STRICT ROLE BOUNDARIES:
- Text-only extraction from local evidence files ONLY.
- Do NOT use `search_web`, do NOT run Google Places / geocoding queries, do NOT run shell commands, do NOT invent missing venue names or branches from memory.
- Read ONLY:
  1. `{EXTRACT_POLICY}` (extraction rules and Korean public context style rules)
  2. `{compact_path}` ({line_count} lines — read ALL lines in <=800-line windows so no scene is missed)
  3. `{ev_path}` (if needed for creator comment coverage)
- Write ONLY ONE file: `{out_path}` using `write_file` (`Overwrite: true`).

WHAT TO EXTRACT:
- Every real, identifiable destination the video meaningfully visits, films, or introduces as a subject (cafes, restaurants, bars, shops, markets, lodging, farms, museums, landmarks, viewpoints, etc.).
- EXCLUDE (and document in `excludedMentions`): passing comparisons, background signs, airports/transit stops, sponsor/ad plugs, temporary exhibition booths/pop-ups without a visited permanent venue, private non-public offices/homes.
- Keep unnamed destinations explicitly unnamed (`observedName`: `"상호 미확인 (...)"`, `confidence`: `"low"`, `needsVerification`: true). NEVER guess a business name or branch.
- Preserve creator comments (`source: "author_comment"`, `startSeconds: null`) and metadata evidence (`startSeconds: null`). Use `sceneStartSeconds: 0` ONLY for genuine timed speech/OCR at 0s; otherwise use `null` if unknown.
- Write `publicContext` in natural Korean written from scratch (3-6 sentences when supported): NO `위치한`/`자리한`/`자리해`/`제공한다`/`선사한다`/`자랑한다`/`기능한다`, NO timestamps like `(12:30)`, NO source/verification notes.

REQUIRED JSON SCHEMA for `{out_path}`:
```json
{{
  "schemaVersion": 1,
  "runId": "{run_id}",
  "contentId": "{vid}",
  "stage": "candidates",
  "status": "complete",
  "inputRefs": [{{"path": "{ev_path}", "sha256": "{ev_sha}"}}],
  "policyRefs": [{{"path": "{EXTRACT_POLICY}", "sha256": "{pol_sha}"}}],
  "concept": "구체적인 지역과 영상 주제 요약",
  "geographicScope": "구체적 지역명",
  "coverageNotes": "검토한 타임라인 범위, 소스 상태, 작성자 댓글 확인 요약",
  "records": [
    {{
      "anchor": "{vid}:<sceneStartSeconds_or_null>:<observedName>",
      "observedName": "근거에서 확인한 상호명 (미확인 시 '상호 미확인 (...)')",
      "nativeName": "원어 표기 (근거에 있을 때만, 없으면 null)",
      "aliases": ["영상/OCR/설명에 나온 다른 표기들"],
      "category": "cafe|restaurant|bar|shop|stay|sightseeing|park|transport|other",
      "observedArea": "동네, 도시, 국가",
      "observedBranch": "지점명 (근거에 있을 때만, 없으면 null)",
      "observedAddress": "주소 (근거에 있을 때만, 없으면 null)",
      "mapsLink": "설명/댓글에 나온 지도 링크 (없으면 null)",
      "sceneStartSeconds": 123,
      "visitRole": "이 영상에서의 방문 역할",
      "dishesAndPrices": ["주문 메뉴와 가격"],
      "creatorAssessment": "진행자/게스트의 구체적 평가",
      "practicalNotes": "웨이팅, 예약, 영업시간, 팁 등 (근거에 있을 때만, 없으면 null)",
      "closedOrMovedNote": "폐업/이전 언급이 있으면 기재, 없으면 null",
      "evidence": [
        {{"quote": "원문 인용", "source": "transcript|whisper|ocr|title|description|author_comment", "startSeconds": 123}}
      ],
      "publicContext": "자연스러운 한국어 공개 소개 문장들",
      "confidence": "high|medium|low",
      "needsVerification": false,
      "reason": "채택 또는 확인 필요 사유",
      "issues": [],
      "visualCheckNeeded": null
    }}
  ],
  "excludedMentions": [{{"mention": "언급된 장소", "reason": "제외 사유"}}],
  "issues": [],
  "counts": {{"candidates": 0, "excluded": 0}},
  "nextAction": "resolve_identities"
}}
```
Set `counts` accurately, write valid JSON to `{out_path}`, and call `finish`.
"""

    async with sem:
        res = await agent(prompt, schema=RESULT_SCHEMA, role=f"Phase3 Extract {vid}", model=model_tier)
        log(f"[Phase3:{model_tier}] {vid}: {res.get('status')} candidates={res.get('candidateCount')} excluded={res.get('excludedCount', 0)}")
        return res


phase(f"Phase 3: Extract Candidates (model={model_tier}, concurrency={concurrency})")
results = await parallel(video_ids, extract_one)
print(json.dumps({"total": len(results), "model": model_tier, "results": results}, ensure_ascii=False, indent=2))
