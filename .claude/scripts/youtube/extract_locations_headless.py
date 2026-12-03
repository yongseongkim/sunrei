"""Extract locations from video metadata and timestamped source evidence.

This script does not geocode, update a Sunrei, or upload data. It writes
``location_candidates.json`` with ``review_pending`` status.

Usage:
    uv run --with openai-codex==0.160.0 python .claude/scripts/youtube/extract_locations_headless.py WORKSPACE
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from _common import video_metadata, workspace
from creator_comments import model_creator_comments
from stage_store import StageStore
from structured_agent import provider_models, run_structured
from evidence_timeline import compact_ocr_events, ensure_timeline
from video_analysis_plugin import skill_directory

SCHEMA_FILE = Path(__file__).with_name("location_candidates.schema.json")
PROMPT_FILE = Path(__file__).parent / "prompts" / "extract_locations.md"
CONFIDENCE = {"low": 0, "medium": 1, "high": 2}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("--window-seconds", type=float, default=1200)
    parser.add_argument("--overlap-seconds", type=float, default=10)
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--restart", action="store_true")
    return parser.parse_args()


def read_json(path):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")
    temporary.replace(path)


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_files(paths):
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda value: value.name):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def load_metadata(ws):
    for file_name in ("metadata.json", "video_info.json"):
        path = ws / file_name
        if path.is_file():
            value = video_metadata(read_json(path))
            if value.get("type") == "video" or value.get("videoId"):
                comments_path = ws / "creator_comments.json"
                if comments_path.is_file():
                    value["creatorComments"] = read_json(comments_path)
                return value
    raise FileNotFoundError(f"No single-video metadata found in {ws}")


def windows(duration, size, overlap):
    if duration <= 0:
        yield 0.0, 0.0
        return
    start = 0.0
    while start < duration:
        end = min(duration, start + size)
        yield start, end
        if end >= duration:
            break
        start = max(start + 1, end - overlap)


def timeline_window(timeline, start, end, compact_ocr=False):
    events = [
        event
        for event in timeline.get("events", [])
        if event.get("endSeconds", 0) >= start
        and event.get("startSeconds", 0) <= end
    ]
    return compact_ocr_events(events) if compact_ocr else events


def make_prompt(metadata, timeline, start, end):
    video_id = metadata.get("videoId") or metadata.get("id")
    comments = model_creator_comments(
        metadata.get("creatorComments"), video_id, metadata.get("channelId")
    )
    metadata_only = not timeline.get("events")
    payload = {
        "metadata": {
            "videoId": video_id,
            "title": metadata.get("title", ""),
            "description": metadata.get("description", ""),
            "chapters": metadata.get("chapters") or [],
            "channelId": metadata.get("channelId", ""),
            "channelName": metadata.get("channelName", ""),
            "playlistId": metadata.get("playlistId", ""),
            "playlistTitle": metadata.get("playlistTitle", ""),
            "publishedAt": metadata.get("publishedAt"),
            "url": metadata.get("url", ""),
            "creatorComments": comments,
        },
        "timeline": {
            "window": None if metadata_only else {"startSeconds": start, "endSeconds": end},
            "metadataOnly": metadata_only,
            "sourceStatus": timeline.get("sources", {}),
            "events": timeline_window(timeline, start, end, compact_ocr=True),
        },
    }
    return (
        (skill_directory() / "SKILL.md").read_text(encoding="utf-8")
        + "\n\n"
        + PROMPT_FILE.read_text(encoding="utf-8")
        + "\n## Input Data\n\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )


def has_metadata_evidence(metadata):
    if any(
        any(character.isalnum() for character in str(metadata.get(field) or ""))
        for field in ("title", "description")
    ):
        return True
    comments = model_creator_comments(
        metadata.get("creatorComments"),
        metadata.get("videoId") or metadata.get("id"),
        metadata.get("channelId"),
    )
    return bool(comments["comments"])


def norm_name(value):
    return re.sub(r"[^0-9a-z가-힣ぁ-んァ-ン一-龥]", "", (value or "").lower())


def merge_unique(values):
    output = []
    seen = set()
    for value in values:
        key = json.dumps(value, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            output.append(value)
    return output


def merge_location(existing, incoming):
    existing["aliases"] = merge_unique(existing.get("aliases", []) + incoming.get("aliases", []))
    existing["evidence"] = merge_unique(existing.get("evidence", []) + incoming.get("evidence", []))
    existing["needsVerification"] = bool(
        existing.get("needsVerification") or incoming.get("needsVerification")
    )
    if CONFIDENCE.get(incoming.get("confidence"), -1) > CONFIDENCE.get(existing.get("confidence"), -1):
        existing["confidence"] = incoming["confidence"]
    for field in ("area", "category"):
        if not existing.get(field) and incoming.get(field):
            existing[field] = incoming[field]
    if len(incoming.get("description", "")) > len(existing.get("description", "")):
        existing["description"] = incoming["description"]
    if incoming.get("reason") and incoming["reason"] not in existing.get("reason", ""):
        existing["reason"] = (existing.get("reason", "") + " " + incoming["reason"]).strip()


def extract(metadata, timeline, model, timeout, window_seconds, overlap_seconds, store=None, force=False):
    if not timeline.get("events") and not has_metadata_evidence(metadata):
        raise ValueError("No timed evidence or meaningful title, description, or creator comments found")
    results = []
    for start, end in windows(
        float(timeline.get("durationSeconds") or 0) if timeline.get("events") else 0,
        window_seconds,
        overlap_seconds,
    ):
        window_label = f"{start:.0f}:{end:.0f}" if timeline.get("events") else "metadata only"
        print(f"location extraction [{window_label}]", flush=True)
        prompt = make_prompt(metadata, timeline, start, end)

        def produce(window_prompt=prompt):
            return run_structured(window_prompt, SCHEMA_FILE, model=model, timeout=timeout,
                                  temp_prefix="sunrei-location-extract-")

        result = store.run(
            f"extract-window-{start:g}-{end:g}",
            {
                "prompt": prompt,
                "model": model,
                "providers": os.environ.get("STRUCTURED_AGENTS", "codex,claude"),
                "providerModels": provider_models(model),
            },
            [PROMPT_FILE, SCHEMA_FILE, Path(__file__), Path(__file__).with_name("creator_comments.py"),
             Path(__file__).with_name("structured_agent.py"), Path(__file__).with_name("codex_headless.py"),
             Path(__file__).with_name("claude_headless.py")], produce, force=force,
        ) if store else produce()
        result["window"] = {
            "startSeconds": start if timeline.get("events") else None,
            "endSeconds": end if timeline.get("events") else None,
            "agent": result.pop("agent", None),
        }
        results.append(result)
    return results


def merge_results(metadata, source_sha, results):
    locations = []
    issues = []
    concepts = []
    scopes = []
    for result in results:
        if result.get("concept") and result["concept"] not in concepts:
            concepts.append(result["concept"])
        if result.get("geographicScope") and result["geographicScope"] not in scopes:
            scopes.append(result["geographicScope"])
        issues.extend(result.get("issues", []))
        for location in result.get("locations", []):
            if not location.get("name", "").strip():
                location["name"] = "상호 미상"
                location["needsVerification"] = True
            times = [e["startSeconds"] for e in location.get("evidence", [])
                     if e.get("source") not in {"title", "description", "author_comment"}
                     and isinstance(e.get("startSeconds"), (int, float))]
            existing = None
            for prior in locations:
                if norm_name(prior["name"]) != norm_name(location["name"]) or norm_name(prior.get("area")) != norm_name(location.get("area")):
                    continue
                prior_times = [e["startSeconds"] for e in prior.get("evidence", [])
                               if e.get("source") not in {"title", "description", "author_comment"}
                               and isinstance(e.get("startSeconds"), (int, float))]
                shared = any(e in prior.get("evidence", []) for e in location.get("evidence", []))
                if (times and prior_times and min(abs(a-b) for a in times for b in prior_times) <= 10) or (not times and not prior_times and shared):
                    existing = prior
                    break
            if existing is not None:
                merge_location(existing, location)
            else:
                location["decision"] = "pending"
                locations.append(location)
    return {
        "schemaVersion": 1,
        "status": "review_pending",
        "videoId": metadata.get("videoId") or metadata.get("id"),
        "title": metadata.get("title", ""),
        "sourceSha256": source_sha,
        "generatedAt": utc_now(),
        "concept": " / ".join(concepts),
        "geographicScope": " / ".join(scopes),
        "locations": locations,
        "issues": merge_unique(issues),
        "windows": [result["window"] for result in results],
    }


def main():
    args = parse_args()
    if args.window_seconds <= 0 or args.overlap_seconds < 0:
        raise ValueError("window-seconds must be positive and overlap-seconds cannot be negative")
    ws = workspace(args.workspace)
    output = ws / "location_candidates.json"
    metadata = load_metadata(ws)
    video_id = metadata.get("videoId") or metadata.get("id")
    timeline, timeline_path = ensure_timeline(ws, video_id)
    if not timeline.get("events") and not has_metadata_evidence(metadata):
        raise ValueError(f"No timed or meaningful metadata evidence found in {ws}")
    metadata_path = ws / ("metadata.json" if (ws / "metadata.json").is_file() else "video_info.json")
    source_paths = [metadata_path, timeline_path]
    if (ws / "creator_comments.json").is_file():
        source_paths.append(ws / "creator_comments.json")
    source_sha = sha256_files(source_paths)
    store = StageStore(ws, video_id)
    if output.is_file() and "text-candidates" not in read_json(store.manifest_path).get("stages", {}):
        previous = read_json(output)
        store.run("legacy-candidates", {"proposal": previous}, [Path(__file__)], lambda: {"proposal": previous})
    results = extract(
        metadata,
        timeline,
        args.model,
        args.timeout,
        args.window_seconds,
        args.overlap_seconds,
        store=store,
        force=args.restart,
    )
    policy_files = [skill_directory() / "SKILL.md", PROMPT_FILE, SCHEMA_FILE]

    def combine():
        candidates = merge_results(metadata, source_sha, results)
        candidates["promptSha256"] = sha256_files(policy_files)
        return candidates
    candidates = store.run("text-candidates", {"sourceSha256": source_sha, "results": results},
                           [*policy_files, Path(__file__)], combine, force=args.restart)
    write_json(output, candidates)
    print(f"review pending -> {output}")


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
