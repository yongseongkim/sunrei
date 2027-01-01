"""Unified CLI for workspace-based YouTube-to-Sunrei batch ingestion.

Provides a single reusable command prefix for metadata, track collection,
evidence compaction, candidate ID stamping, Places matching, and final export
across one or more playlist/video workspaces:

    uv run python .claude/scripts/youtube/ingest_workspace.py <subcommand> [options]

Subcommands:
    find-playlists    Check which channel playlists contain the given video IDs/URLs
    check-db          Inspect existing Sunrei Sources, tags, and YouTube channel resources
    fetch-metadata    Batch-fetch full video metadata and verified creator comments
    collect-tracks    Collect captions, MLX Whisper, Apple Vision OCR, and evidence timelines
    build-evidence    Build 01-evidence.json and timeline_compact.txt from collected runs
    stamp-ids         Validate 02-candidates.json and stamp stable candidateIds + manifest.json
    match-places      Query Google Places API for ready 03-identities.json entries -> 04-matches.json
    export-locations  Validate 05-review.json and export verified locations.json per workspace
    sync-closures     Verify created Sunreis and patch confirmed isClosed Places via Admin API
    status            Print per-stage completion summary across workspace(s)
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_SCRIPTS_PARENT = _SCRIPT_DIR.parent
for _p in (str(_SCRIPT_DIR), str(_SCRIPTS_PARENT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _common import (  # noqa: E402
    LOCAL_SERVER,
    PROD_SERVER,
    ROOT,
    http_json,
    load_google_api_key,
    read_json,
    workspace,
    write_json_atomic,
)
from common.admin_api import AdminApiClient  # noqa: E402
from creator_comments import collect_creator_comments  # noqa: E402
from evidence_timeline import compact_ocr_events, ensure_timeline  # noqa: E402
from fetch_info import parse_url  # noqa: E402
from geocode import (  # noqa: E402
    FIELDS,
    PLACES,
    extract_maps_cid,
    is_non_venue_place,
    normalize_place,
    pick_best_candidate,
    resolve_short_map_url,
    venue_warning,
)
from renew_playlists import (  # noqa: E402
    asr_to_audio_transcript,
    has_segments,
    normalized_segments,
    ocr_jsonl_to_onscreen_text,
)
from video_analysis_plugin import skill_directory  # noqa: E402

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
EXTRACT_TRANSCRIPT = _SCRIPT_DIR / "extract_transcript.py"
SOURCE_POLICY = ROOT / ".agents/skills/youtube-extract-locations/references/source-evidence.md"
GEO_POLICY = ROOT / ".agents/skills/youtube-extract-locations/references/geocoding-and-review.md"

BANNED_STYLE_RE = re.compile(
    r"(위치한|위치해|자리한|자리해|제공한다|제공하며|선사한다|선사하며|자랑한다|자랑하며|기능한다)"
)
TIMESTAMP_RE = re.compile(r"\(\d{1,2}:\d{2}\)")
DEFAULT_DESTINATION_FOCUS = (
    "영상에서 실제 방문하거나 소개하는 모든 실제 장소"
    " (음식점·카페·바·숙소·상점·시장·명소·체험·농장 포함; 단순 비교·지나가는 언급·임시 팝업·전시 부스·스폰서 홍보 제외)"
)


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_iso8601_duration(dur):
    if not dur:
        return 0
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(dur))
    if not m:
        return 0
    h, mn, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mn * 60 + s


def parse_video_id(value):
    text = str(value).strip()
    if "://" in text or "youtu" in text:
        vid, _ = parse_url(text)
        if vid:
            return vid
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
        return text
    raise ValueError(f"Could not extract a YouTube video ID from: {value}")


def yt_get(path, params):
    status, body = http_json("GET", f"{YOUTUBE_API}/{path}?" + urllib.parse.urlencode(params), timeout=60)
    if status != 200:
        raise RuntimeError(f"YouTube API {status} on {path}: {str(body)[:400]}")
    return body


def require_api_key():
    key = load_google_api_key()
    if not key:
        raise RuntimeError("No Google API key found in YOUTUBE_API_KEY or application-local.conf")
    return key


def default_run_id(ws_ids):
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    prefix = ws_ids[0] if len(ws_ids) == 1 else f"batch-{len(ws_ids)}ws"
    return f"{prefix}-{day}"


def load_workspace_plan(ws_ids, video_filter=None):
    """Load one or more workspaces (playlist or single video) and map unique videos.

    When multiple playlists share a video, the first workspace listed owns the
    primary ``runs/{vid}`` and ``review/{vid}`` directory, and later workspaces
    symlink to it. Every video keeps its complete ``playlists[]`` membership.
    """
    ws_paths = {}
    ws_infos = {}
    ordered_vids = []
    primary_ws = {}
    playlists_by_vid = {}
    ws_video_lists = {}

    for ws_id in ws_ids:
        ws = workspace(ws_id)
        info_path = ws / "video_info.json"
        if not info_path.is_file():
            raise FileNotFoundError(f"{info_path} not found. Run fetch_info.py first.")
        info = read_json(info_path)
        canon_id = info.get("id") or ws.name
        ws_paths[canon_id] = ws
        ws_infos[canon_id] = info
        vlist = []
        if info.get("type") == "playlist":
            for v in info.get("selectedVideos") or []:
                vid = v["videoId"]
                vlist.append(vid)
                playlists_by_vid.setdefault(vid, []).append({
                    "playlistId": canon_id,
                    "playlistTitle": info.get("title", ""),
                    "position": v.get("position"),
                })
                if vid not in primary_ws:
                    primary_ws[vid] = canon_id
                    ordered_vids.append(vid)
        else:
            vid = info.get("id") or canon_id
            vlist.append(vid)
            playlists_by_vid.setdefault(vid, [])
            if vid not in primary_ws:
                primary_ws[vid] = canon_id
                ordered_vids.append(vid)
        ws_video_lists[canon_id] = vlist

    if video_filter:
        wanted = [v.strip() for v in video_filter.split(",") if v.strip()]
        wanted_set = set(wanted)
        unknown = [v for v in wanted if v not in primary_ws]
        if unknown:
            raise ValueError(f"Requested video IDs not in supplied workspaces: {unknown}")
        ordered_vids = [v for v in ordered_vids if v in wanted_set]

    return {
        "ws_ids": list(ws_paths.keys()),
        "ws_paths": ws_paths,
        "ws_infos": ws_infos,
        "ws_video_lists": ws_video_lists,
        "ordered_vids": ordered_vids,
        "primary_ws": primary_ws,
        "playlists_by_vid": playlists_by_vid,
    }


def run_dir_for(plan, vid):
    ws_id = plan["primary_ws"][vid]
    ws = plan["ws_paths"][ws_id]
    if plan["ws_infos"][ws_id].get("type") == "video" and (ws / "metadata.json").is_file() and not (ws / "runs" / vid).exists():
        return ws
    return ws / "runs" / vid


def review_dir_for(plan, vid):
    ws_id = plan["primary_ws"][vid]
    ws = plan["ws_paths"][ws_id]
    return ws / "review" / vid


def ensure_shared_symlinks(plan, vid, subdir):
    """Symlink shared videos from secondary workspaces to the primary workspace."""
    owner = plan["primary_ws"][vid]
    owner_dir = plan["ws_paths"][owner] / subdir / vid
    for ws_id in plan["ws_ids"]:
        if ws_id == owner or vid not in plan["ws_video_lists"][ws_id]:
            continue
        link_parent = plan["ws_paths"][ws_id] / subdir
        link_parent.mkdir(parents=True, exist_ok=True)
        link_path = link_parent / vid
        rel_target = Path(os.path.relpath(owner_dir, link_parent))
        if link_path.is_symlink():
            if Path(os.readlink(link_path)) == rel_target:
                continue
            link_path.unlink()
        if not link_path.exists():
            os.symlink(rel_target, link_path)


def cmd_find_playlists(args):
    key = require_api_key()
    video_ids = [parse_video_id(v) for v in args.videos]
    resp = yt_get("videos", {"id": ",".join(video_ids), "part": "snippet,contentDetails", "key": key})

    videos = {}
    channels = set(args.extra_channel or [])
    for it in resp.get("items") or []:
        vid = it["id"]
        sn = it["snippet"]
        videos[vid] = {
            "id": vid,
            "title": sn.get("title"),
            "channelId": sn.get("channelId"),
            "channelTitle": sn.get("channelTitle"),
            "publishedAt": sn.get("publishedAt"),
            "duration": (it.get("contentDetails") or {}).get("duration"),
        }
        if sn.get("channelId"):
            channels.add(sn["channelId"])

    print("=== VIDEOS ===")
    for vid in video_ids:
        print(json.dumps(videos.get(vid, {"id": vid, "error": "not_found"}), ensure_ascii=False))

    print("\n=== CHANNEL PLAYLISTS ===")
    for cid in sorted(channels):
        print(f"\nChannel: {cid}")
        pls, page = [], None
        while True:
            params = {"channelId": cid, "part": "snippet,contentDetails", "maxResults": 50, "key": key}
            if page:
                params["pageToken"] = page
            r = yt_get("playlists", params)
            for it in r.get("items") or []:
                pls.append({
                    "id": it["id"],
                    "title": it["snippet"].get("title"),
                    "count": (it.get("contentDetails") or {}).get("itemCount"),
                })
            page = r.get("nextPageToken")
            if not page:
                break
        print(f"  Total playlists: {len(pls)}")
        for pl in pls:
            vids_in_pl, p2 = set(), None
            while True:
                params = {"playlistId": pl["id"], "part": "snippet", "maxResults": 50, "key": key}
                if p2:
                    params["pageToken"] = p2
                r2 = yt_get("playlistItems", params)
                for it in r2.get("items") or []:
                    rid = (it["snippet"].get("resourceId") or {}).get("videoId")
                    if rid:
                        vids_in_pl.add(rid)
                p2 = r2.get("nextPageToken")
                if not p2:
                    break
            hits = [v for v in video_ids if v in vids_in_pl]
            if hits or args.all:
                marker = f"  <-- MATCH: {hits}" if hits else ""
                print(f"  - {pl['id']} ({pl['count']} items): {pl['title']}{marker}")


def cmd_check_db(args):
    base_url = LOCAL_SERVER if args.local else PROD_SERVER
    api = AdminApiClient(base_url=base_url)
    sources = api._paged("/admin/sources", query={"q": args.query} if args.query else None)
    if args.channel:
        matching = [
            s for s in sources
            if args.channel in (s.get("externalUrl") or "")
            or (args.query and args.query.lower() in (s.get("name") or "").lower())
        ]
    else:
        matching = sources
    print(f"SERVER: {base_url}")
    print(f"SOURCES (total returned={len(sources)}, matched={len(matching)}):")
    for s in matching:
        print(f"  - {s.get('id')} [{s.get('type')}] {s.get('name')} ({s.get('externalUrl')})")

    tags = api.request("GET", "/admin/tags", query={"size": 100})
    tag_rows = [(t["id"], t.get("labelKo"), t.get("labelEn")) for t in (tags.get("data") or [])]
    print(f"TAGS ({len(tag_rows)}): {json.dumps(tag_rows, ensure_ascii=False)}")

    if args.channel:
        res = api._optional(f"/admin/resources/youtube/{args.channel}")
        if res:
            sunreis = res.get("sunreis") or []
            print(f"CHANNEL_RESOURCES ({args.channel}): {len(sunreis)} sunrei(s)")
            for sr in sunreis:
                print(f"  - {sr.get('id')}: {sr.get('title')} (spots={len(sr.get('spots') or [])}, link={sr.get('link')})")
        else:
            print(f"CHANNEL_RESOURCES ({args.channel}): none")


def cmd_fetch_metadata(args):
    key = require_api_key()
    plan = load_workspace_plan(args.workspaces, args.videos)
    ordered = plan["ordered_vids"]

    details = {}
    for i in range(0, len(ordered), 50):
        chunk = ordered[i:i + 50]
        resp = yt_get("videos", {"id": ",".join(chunk), "part": "snippet,contentDetails,status", "key": key})
        for it in resp.get("items") or []:
            details[it["id"]] = it

    desc_maps = {ws_id: {} for ws_id in plan["ws_ids"]}
    total_sec = 0
    cc_stats = Counter()
    total_cc = 0
    manual_caps = 0

    for idx, vid in enumerate(ordered, 1):
        rdir = run_dir_for(plan, vid)
        rdir.mkdir(parents=True, exist_ok=True)
        ensure_shared_symlinks(plan, vid, "runs")

        it = details.get(vid)
        if not it:
            meta = {
                "videoId": vid,
                "id": vid,
                "unavailable": True,
                "playlists": plan["playlists_by_vid"][vid],
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
            write_json_atomic(rdir / "metadata.json", meta)
            continue

        sn = it["snippet"]
        cd = it.get("contentDetails") or {}
        st = it.get("status") or {}
        dur_sec = parse_iso8601_duration(cd.get("duration"))
        total_sec += dur_sec
        if cd.get("caption") == "true":
            manual_caps += 1

        thumbs = sn.get("thumbnails") or {}
        meta = {
            "type": "video",
            "videoId": vid,
            "id": vid,
            "title": sn.get("title", ""),
            "description": sn.get("description", ""),
            "channelId": sn.get("channelId", ""),
            "channelName": sn.get("channelTitle", ""),
            "publishedAt": sn.get("publishedAt"),
            "duration": cd.get("duration"),
            "durationSeconds": dur_sec,
            "captionAvailableFlag": cd.get("caption"),
            "privacyStatus": st.get("privacyStatus"),
            "embeddable": st.get("embeddable"),
            "thumbnailUrl": (thumbs.get("maxres") or thumbs.get("high") or thumbs.get("default") or {}).get("url"),
            "thumbnails": thumbs,
            "tags": sn.get("tags") or [],
            "url": f"https://www.youtube.com/watch?v={vid}",
            "playlists": plan["playlists_by_vid"][vid],
        }
        write_json_atomic(rdir / "metadata.json", meta)
        write_json_atomic(rdir / "descriptions.json", {vid: {"description": meta["description"]}})

        for ws_id in plan["ws_ids"]:
            if vid in plan["ws_video_lists"][ws_id]:
                desc_maps[ws_id][vid] = {"title": meta["title"], "description": meta["description"]}

        cc_path = rdir / "creator_comments.json"
        cc = None
        if cc_path.is_file() and not args.force_comments:
            existing = read_json(cc_path)
            if existing.get("status") in ("complete", "disabled", "partial"):
                cc = existing
        if cc is None:
            cc = collect_creator_comments(
                vid,
                meta["channelId"],
                key,
                max_thread_pages=args.max_thread_pages,
                max_reply_pages=args.max_reply_pages,
            )
            write_json_atomic(cc_path, cc)

        cc_stats[cc.get("status", "failed")] += 1
        total_cc += len(cc.get("comments") or [])
        if idx % 15 == 0 or idx == len(ordered):
            print(f"  fetched metadata+comments {idx}/{len(ordered)}...", flush=True)

    for ws_id, dmap in desc_maps.items():
        if dmap:
            write_json_atomic(plan["ws_paths"][ws_id] / "descriptions.json", dmap)

    print(
        f"DONE fetch-metadata: videos={len(ordered)}, totalDuration={total_sec/3600:.2f}h, "
        f"manualCaptions={manual_caps}/{len(ordered)}, creatorComments={total_cc} ({dict(cc_stats)})"
    )


def pick_ocr_languages(meta):
    text = f"{meta.get('title', '')} {meta.get('description', '')}".lower()
    if any(k in text for k in ("일본", "도쿄", "교토", "오사카", "후쿠오카", "삿포로", "scaj", "tokyo", "kyoto", "osaka", "japan")):
        return ["ko-KR", "ja-JP", "en-US"]
    if any(k in text for k in ("대만", "타이베이", "홍콩", "마카오", "taipei", "taiwan", "hong kong", "macau")):
        return ["ko-KR", "zh-Hant", "en-US"]
    if any(k in text for k in ("상하이", "상해", "광저우", "베이징", "중국", "shanghai", "guangzhou", "beijing", "china")):
        return ["ko-KR", "zh-Hans", "en-US"]
    return ["ko-KR", "en-US"]


def _yt_dlp_base():
    return ["yt-dlp"] if shutil.which("yt-dlp") else ["uv", "run", "--with", "yt-dlp[default]", "yt-dlp"]


def _download_media_720p(run_dir, video_url, video_only=False, timeout=2400):
    source_dir = run_dir / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    existing = [p for p in source_dir.iterdir() if p.is_file() and not p.name.endswith(".part")]
    if existing:
        return existing[0]
    extra = []
    if os.environ.get("SUNREI_YT_COOKIES"):
        extra += ["--cookies", os.environ["SUNREI_YT_COOKIES"]]
    elif os.environ.get("SUNREI_YT_BROWSER"):
        extra += ["--cookies-from-browser", os.environ["SUNREI_YT_BROWSER"]]
    fmt = (
        "bestvideo[height<=720][fps<=35][ext=mp4]/bestvideo[height<=720][fps<=35]/bestvideo[height<=720]/best[height<=720]"
        if video_only
        else "bestvideo[height<=720][fps<=35][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720][fps<=35]+bestaudio/bestvideo[height<=720]+bestaudio/best[height<=720]/best"
    )
    output_template = str(source_dir / "%(id)s.%(ext)s")
    cmd = [
        *_yt_dlp_base(),
        "--no-playlist",
        "-N", "4",
        "-f", fmt,
        "--merge-output-format", "mp4",
        *extra,
        "-o", output_template,
        "--print", "after_move:filepath",
        "--",
        video_url,
    ]
    res = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout)
    if res.returncode != 0 and "sign in to confirm you're not a bot" in f"{res.stderr or ''}\n{res.stdout or ''}".lower():
        # mweb often exposes only combined 360p format 18, so omit bestvideo-only selectors on retry.
        mweb_args = ["--extractor-args", "youtube:player_client=mweb"]
        if not shutil.which("deno") and shutil.which("node"):
            mweb_args += ["--js-runtimes", "node"]
        fallback_cmd = [
            *_yt_dlp_base(),
            "--no-playlist",
            *mweb_args,
            *extra,
            "-o", output_template,
            "--print", "after_move:filepath",
            "--",
            video_url,
        ]
        res = subprocess.run(fallback_cmd, text=True, capture_output=True, timeout=timeout)
    if res.returncode != 0:
        details = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(f"yt-dlp failed ({res.returncode}): {details[-1200:]}")
    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    if not lines or not Path(lines[-1]).is_file():
        raise RuntimeError(f"yt-dlp did not output file path: {res.stdout[-500:]}")
    return Path(lines[-1])


def _fetch_captions_one(run_dir, vid):
    cap_path = run_dir / "captions.json"
    if cap_path.is_file():
        try:
            existing = read_json(cap_path)
            if has_segments(existing) or existing.get("error") == "no_transcript_available":
                return existing, False
        except Exception:
            pass
    cmd = ["uv", "run", "--with", "youtube-transcript-api", "python", str(EXTRACT_TRANSCRIPT), vid]
    res = subprocess.run(cmd, text=True, capture_output=True, timeout=180)
    try:
        data = json.loads(res.stdout)
    except Exception:
        data = {"videoId": vid, "error": f"parse_error: {(res.stderr or res.stdout)[-400:]}"}
    write_json_atomic(cap_path, data)
    return data, True


def _is_ip_blocked(cap_result):
    err = str((cap_result or {}).get("error") or "").lower()
    return any(k in err for k in ("requestblocked", "ipblocked", "429", "too many requests", "blocked"))


def _captions_cover_korean(cap_result, duration_seconds):
    if not has_segments(cap_result):
        return False
    lang = str(cap_result.get("language") or "").lower()
    if not lang.startswith("ko"):
        return False
    segs = cap_result.get("segments") or []
    if not segs:
        return False
    last_end = max(float(s.get("start") or 0) + float(s.get("duration") or 0) for s in segs)
    if duration_seconds and duration_seconds > 60:
        return last_end >= duration_seconds * 0.70 and len(segs) >= 15
    return True


def _write_best_primary_transcript(run_dir, meta, captions, audio, onscreen):
    is_manual = meta.get("captionAvailableFlag") == "true"
    dur = int(meta.get("durationSeconds") or 0)
    if is_manual and _captions_cover_korean(captions, dur):
        primary, source = captions, "youtube_captions"
    elif has_segments(audio):
        primary, source = audio, "whisper"
    elif has_segments(captions):
        primary, source = captions, "youtube_captions"
    elif has_segments(onscreen):
        primary, source = onscreen, "ocr_frames"
    else:
        primary, source = {}, "unavailable"

    segments = normalized_segments(primary) if has_segments(primary) else []
    full_text = " ".join(s["text"] for s in segments)
    value = {
        "videos": [{
            "videoId": meta["videoId"],
            "title": meta.get("title", ""),
            "language": primary.get("language", "unknown") if isinstance(primary, dict) else "unknown",
            "source": source,
            "segments": segments,
            "fullText": full_text,
            "cleanedText": full_text,
            "approved": False,
        }]
    }
    write_json_atomic(run_dir / "transcripts.json", value)
    return value


def _run_ocr_for_video(run_dir, vid, media_path, meta, interval_sec):
    onscreen_path = run_dir / "onscreen_text.json"
    if onscreen_path.is_file():
        try:
            existing = read_json(onscreen_path)
            if has_segments(existing):
                return existing, 0.0
        except Exception:
            pass
    t0 = time.time()
    skill = skill_directory()
    ocr_script = skill / "scripts" / "ocr.swift"
    ocr_path = run_dir / "ocr.jsonl"
    langs = pick_ocr_languages(meta)
    fps = 1.0 / interval_sec
    frames_dir = run_dir / "ocr-frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [
                "ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-i", str(media_path),
                "-vf", f"fps={fps:g}:start_time=0:round=up",
                "-q:v", "3",
                str(frames_dir / "%07d.jpg"),
            ],
            check=True, text=True, capture_output=True, timeout=3600,
        )
        subprocess.run(
            ["swift", str(ocr_script), str(frames_dir), f"{fps:g}", str(ocr_path), ",".join(langs)],
            check=True, text=True, capture_output=True, timeout=7200,
        )
        result = ocr_jsonl_to_onscreen_text(vid, ocr_path, langs)
        write_json_atomic(onscreen_path, result)
        return result, time.time() - t0
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)


def _run_whisper_for_video(run_dir, vid, media_path, model_name, language="ko"):
    audio_path = run_dir / "audio_transcript.json"
    if audio_path.is_file():
        try:
            existing = read_json(audio_path)
            if has_segments(existing):
                return existing, 0.0
        except Exception:
            pass
    t0 = time.time()
    skill = skill_directory()
    transcribe_script = skill / "scripts" / "transcribe.py"
    asr_path = run_dir / "asr.json"
    subprocess.run(
        [
            "uv", "run", "--with", "mlx-whisper",
            "python", str(transcribe_script),
            str(media_path), str(asr_path),
            "--model", model_name,
            "--language", language,
        ],
        check=True, text=True, capture_output=True, timeout=7200,
    )
    result = asr_to_audio_transcript(vid, read_json(asr_path))
    write_json_atomic(audio_path, result)
    return result, time.time() - t0


def _finalize_timeline(run_dir, vid, meta, cap_res, audio_res, ocr_res, members_only, elapsed, failed=False):
    _write_best_primary_transcript(run_dir, meta, cap_res, audio_res, ocr_res)
    timeline, _ = ensure_timeline(run_dir, vid, force=True)
    status = {
        "videoId": vid,
        "status": "skipped_members_only" if members_only else ("failed" if failed else "ready"),
        "membersOnly": members_only,
        "captionsReady": has_segments(cap_res),
        "captionsManual": meta.get("captionAvailableFlag") == "true",
        "captionsLang": cap_res.get("language") if isinstance(cap_res, dict) else None,
        "whisperReady": has_segments(audio_res),
        "ocrReady": has_segments(ocr_res),
        "ocrSegments": len((ocr_res or {}).get("segments") or []),
        "timelineEvents": len(timeline.get("events") or []),
        "elapsedSeconds": round(elapsed, 1),
    }
    write_json_atomic(run_dir / "collection_status.json", status)
    return status


def cmd_collect_tracks(args):
    plan = load_workspace_plan(args.workspaces, args.videos)
    vids = plan["ordered_vids"]

    todo, metas = [], {}
    for vid in vids:
        rdir = run_dir_for(plan, vid)
        meta = read_json(rdir / "metadata.json")
        metas[vid] = meta
        st_path = rdir / "collection_status.json"
        if st_path.is_file() and not args.force:
            st = read_json(st_path)
            if st.get("status") == "skipped_members_only":
                continue
            if st.get("status") == "ready" and st.get("ocrReady") and (st.get("captionsReady") or st.get("whisperReady")):
                is_manual = meta.get("captionAvailableFlag") == "true"
                if args.whisper_mode == "always" and not st.get("whisperReady"):
                    pass
                elif args.whisper_mode == "missing_or_auto" and (not is_manual) and not st.get("whisperReady"):
                    pass
                else:
                    continue
        todo.append(vid)

    # Fetch manual captions first while media workers start on auto-caption videos,
    # so manual-caption videos can download video-only streams without extra waiting.
    manual_vids = [v for v in todo if metas[v].get("captionAvailableFlag") == "true"]
    auto_vids = [v for v in todo if metas[v].get("captionAvailableFlag") != "true"]
    cap_order = manual_vids if args.manual_captions_only else (manual_vids + auto_vids)
    dl_order = sorted(auto_vids, key=lambda v: int(metas[v].get("durationSeconds") or 0)) + \
               sorted(manual_vids, key=lambda v: int(metas[v].get("durationSeconds") or 0))

    print(
        f"collect-tracks: total={len(vids)}, already_done={len(vids)-len(todo)}, "
        f"todo={len(todo)} (manual_cap={len(manual_vids)}, auto_cap={len(auto_vids)}), "
        f"ocr={args.ocr_interval}s (long={args.long_ocr_interval}s), workers={args.ocr_workers}, "
        f"whisper_mode={args.whisper_mode}",
        flush=True,
    )
    if not todo:
        return

    cap_results = {}
    cap_ready_events = {vid: threading.Event() for vid in todo}
    whisper_lock = threading.Lock()
    print_lock = threading.Lock()
    stats = {"done": 0, "failed": 0, "members_only": 0}
    t_run_start = time.time()

    def log(msg):
        with print_lock:
            print(f"[{(time.time() - t_run_start)/60.0:5.1f}m] {msg}", flush=True)

    cap_order_set = set(cap_order)
    for vid in todo:
        if vid not in cap_order_set:
            rdir = run_dir_for(plan, vid)
            cap_path = rdir / "captions.json"
            cap_results[vid] = read_json(cap_path) if cap_path.is_file() else {"videoId": vid, "error": "skipped_auto_whisper_primary"}
            cap_ready_events[vid].set()

    def caption_loop():
        if args.skip_captions:
            for vid in cap_order:
                rdir = run_dir_for(plan, vid)
                cap_path = rdir / "captions.json"
                cap_results[vid] = read_json(cap_path) if cap_path.is_file() else {"videoId": vid, "error": "skipped"}
                cap_ready_events[vid].set()
            return

        consec_blocks, blocked = 0, False
        for i, vid in enumerate(cap_order):
            rdir = run_dir_for(plan, vid)
            if blocked:
                cap_path = rdir / "captions.json"
                res = read_json(cap_path) if cap_path.is_file() else {"videoId": vid, "error": "ip_blocked_skipped"}
                if not cap_path.is_file():
                    write_json_atomic(cap_path, res)
                cap_results[vid] = res
                cap_ready_events[vid].set()
                continue

            res, made_request = _fetch_captions_one(rdir, vid)
            cap_results[vid] = res
            cap_ready_events[vid].set()
            if has_segments(res):
                consec_blocks = 0
                log(f"  [cap {i+1}/{len(cap_order)}] {vid}: OK ({res.get('language')}, {len(res['segments'])} segs)")
            elif _is_ip_blocked(res):
                consec_blocks += 1
                log(f"  [cap {i+1}/{len(cap_order)}] {vid}: BLOCKED ({consec_blocks})")
                if consec_blocks >= 2:
                    blocked = True
                    log("  [cap] Stopping caption requests (IP blocked); Whisper + OCR will handle remaining.")
            else:
                consec_blocks = 0
                log(f"  [cap {i+1}/{len(cap_order)}] {vid}: {str(res.get('error'))[:120]}")
            if made_request and i + 1 < len(cap_order) and not blocked:
                time.sleep(random.uniform(args.caption_min_delay, args.caption_max_delay))

    cap_thread = threading.Thread(target=caption_loop, daemon=True)
    cap_thread.start()

    media_queue = queue.Queue(maxsize=max(4, args.ocr_workers + 2))

    def download_loop():
        for idx, vid in enumerate(dl_order, 1):
            rdir = run_dir_for(plan, vid)
            meta = metas[vid]
            if meta.get("unavailable"):
                media_queue.put((vid, None, "unavailable", False))
                continue
            is_manual = meta.get("captionAvailableFlag") == "true"
            dur = int(meta.get("durationSeconds") or 0)
            if is_manual and not args.skip_captions and args.whisper_mode != "always":
                cap_ready_events[vid].wait(timeout=600)
            cap_now = cap_results.get(vid)
            video_only = bool(
                args.whisper_mode in ("missing_only", "missing_or_auto", "never")
                and is_manual
                and _captions_cover_korean(cap_now, dur)
            )
            ocr_done = (rdir / "onscreen_text.json").is_file() and has_segments(read_json(rdir / "onscreen_text.json"))
            whisper_done = (rdir / "audio_transcript.json").is_file() and has_segments(read_json(rdir / "audio_transcript.json"))
            if ocr_done and (whisper_done or video_only or args.whisper_mode == "never"):
                media_queue.put((vid, None, "cached", video_only))
                continue
            t0 = time.time()
            try:
                mp = _download_media_720p(rdir, meta["url"], video_only=video_only)
                log(f"[dl {idx}/{len(dl_order)}] {vid}: {mp.name} ({mp.stat().st_size/1e6:.1f}MB, vo={video_only}) in {time.time()-t0:.1f}s")
                media_queue.put((vid, mp, None, video_only))
            except Exception as exc:
                log(f"[dl {idx}/{len(dl_order)}] {vid}: FAILED — {str(exc)[:180]}")
                media_queue.put((vid, None, str(exc), video_only))
            if idx < len(dl_order):
                time.sleep(random.uniform(1.5, 3.0))
        for _ in range(args.ocr_workers):
            media_queue.put(None)

    def process_worker(worker_id):
        while True:
            item = media_queue.get()
            if item is None:
                media_queue.task_done()
                return
            vid, media_path, dl_err, video_only = item
            rdir = run_dir_for(plan, vid)
            meta = metas[vid]
            t_start = time.time()
            try:
                if dl_err == "unavailable":
                    stats["failed"] += 1
                    continue
                if dl_err and dl_err != "cached":
                    members_only = "members-only" in dl_err.lower() or "members only" in dl_err.lower()
                    cap_ready_events[vid].wait(timeout=60)
                    cap_res = cap_results.get(vid) or {"videoId": vid, "error": "timeout"}
                    audio_res = {"videoId": vid, "error": dl_err}
                    ocr_res = {"videoId": vid, "error": dl_err}
                    write_json_atomic(rdir / "audio_transcript.json", audio_res)
                    write_json_atomic(rdir / "onscreen_text.json", ocr_res)
                    _finalize_timeline(rdir, vid, meta, cap_res, audio_res, ocr_res, members_only, time.time() - t_start, failed=not members_only)
                    stats["members_only" if members_only else "failed"] += 1
                    continue

                dur = int(meta.get("durationSeconds") or 0)
                interval = args.long_ocr_interval if dur > 3600 else args.ocr_interval
                if media_path is not None:
                    ocr_res, ocr_sec = _run_ocr_for_video(rdir, vid, media_path, meta, interval)
                else:
                    ocr_res, ocr_sec = read_json(rdir / "onscreen_text.json"), 0.0

                is_manual = meta.get("captionAvailableFlag") == "true"
                cap_res = cap_results.get(vid)
                has_good_manual_ko = is_manual and _captions_cover_korean(cap_res, dur)
                if args.whisper_mode == "always":
                    need_whisper = True
                elif args.whisper_mode == "never":
                    need_whisper = False
                elif args.whisper_mode == "missing_or_auto":
                    need_whisper = not has_good_manual_ko
                else:
                    need_whisper = not _captions_cover_korean(cap_res, dur)

                audio_res = {"videoId": vid, "error": "skipped_manual_korean_captions_ready"}
                whisper_sec = 0.0
                if (rdir / "audio_transcript.json").is_file() and has_segments(read_json(rdir / "audio_transcript.json")):
                    audio_res = read_json(rdir / "audio_transcript.json")
                elif need_whisper and media_path is not None and not video_only:
                    with whisper_lock:
                        audio_res, whisper_sec = _run_whisper_for_video(rdir, vid, media_path, args.whisper_model, language=args.whisper_language)
                else:
                    write_json_atomic(rdir / "audio_transcript.json", audio_res)

                shutil.rmtree(rdir / "source", ignore_errors=True)
                if cap_res is None:
                    cap_path = rdir / "captions.json"
                    cap_res = read_json(cap_path) if cap_path.is_file() else {"videoId": vid, "error": "skipped_auto_whisper_primary"}

                st = _finalize_timeline(rdir, vid, meta, cap_res, audio_res, ocr_res, False, time.time() - t_start)
                stats["done"] += 1
                log(
                    f"[w{worker_id}] DONE {vid} ({stats['done']}/{len(todo)}): "
                    f"dur={dur//60}m{dur%60:02d}s ocr={ocr_sec:.1f}s({st['ocrSegments']}) "
                    f"wh={whisper_sec:.1f}s({'ok' if st['whisperReady'] else 'skip'}) "
                    f"cap={'ok' if st['captionsReady'] else 'no'} ev={st['timelineEvents']}"
                )
            except Exception as exc:
                stats["failed"] += 1
                log(f"[w{worker_id}] ERROR {vid}: {exc}")
                shutil.rmtree(rdir / "source", ignore_errors=True)
                shutil.rmtree(rdir / "ocr-frames", ignore_errors=True)
            finally:
                media_queue.task_done()

    dl_thread = threading.Thread(target=download_loop, daemon=True)
    dl_thread.start()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.ocr_workers) as pool:
        for f in [pool.submit(process_worker, i + 1) for i in range(args.ocr_workers)]:
            f.result()
    dl_thread.join(timeout=10)
    print(f"DONE collect-tracks: {stats} in {(time.time()-t_run_start)/60:.1f} min", flush=True)


def _fmt_time(sec):
    s = max(0, int(round(float(sec or 0))))
    h, rem = divmod(s, 3600)
    m, sec_rem = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec_rem:02d}" if h else f"{m:02d}:{sec_rem:02d}"


def build_evidence_one(plan, vid, run_id):
    rdir = run_dir_for(plan, vid)
    rev_dir = review_dir_for(plan, vid)
    rev_dir.mkdir(parents=True, exist_ok=True)
    ensure_shared_symlinks(plan, vid, "review")

    meta_path = rdir / "metadata.json"
    tl_path = rdir / "evidence_timeline.json"
    cc_path = rdir / "creator_comments.json"
    st_path = rdir / "collection_status.json"

    meta = read_json(meta_path)
    tl = read_json(tl_path) if tl_path.is_file() else {"events": [], "sources": {}, "durationSeconds": 0}
    cc = read_json(cc_path) if cc_path.is_file() else {"status": "missing", "comments": [], "coverage": {}}
    col_st = read_json(st_path) if st_path.is_file() else {}

    events = tl.get("events") or []
    compacted = compact_ocr_events(events, max_gap_seconds=4.0)
    ocr_counts = Counter(e["text"].strip() for e in compacted if e.get("source") == "ocr" and e.get("text"))
    static_watermarks = sorted(t for t, c in ocr_counts.items() if c >= 60 and len(t) <= 25)
    wm_set = set(static_watermarks)

    lines = [
        f"VIDEO_ID: {vid}",
        f"TITLE: {meta.get('title', '')}",
        f"URL: {meta.get('url', '')}",
        f"PUBLISHED_AT: {meta.get('publishedAt', '')}",
        f"DURATION_SECONDS: {meta.get('durationSeconds', 0)}",
        f"PLAYLISTS: {json.dumps(meta.get('playlists', []), ensure_ascii=False)}",
        f"SOURCES: {json.dumps(tl.get('sources', {}), ensure_ascii=False)}",
        f"FILTERED_STATIC_WATERMARKS: {json.dumps(static_watermarks, ensure_ascii=False)}",
        "DESCRIPTION:",
        meta.get("description", ""),
        "",
        "CREATOR_COMMENTS:",
    ]
    comments = cc.get("comments") or []
    if comments:
        for c in comments:
            txt = (c.get("textOriginal") or c.get("textDisplay") or c.get("text") or "").replace("\n", " / ")
            cid = c.get("commentId") or c.get("id") or ""
            pub = c.get("publishedAt") or ""
            lines.append(f"- [{cid} | {pub}] {txt}")
    else:
        lines.append("(none)")
    lines.extend(["", "=== TIMELINE (compacted OCR + full speech) ==="])

    kept = 0
    for e in compacted:
        src = e.get("source", "")
        txt = (e.get("text") or "").strip()
        if not txt or (src == "ocr" and txt in wm_set):
            continue
        s0 = float(e.get("startSeconds") or 0)
        s1 = float(e.get("endSeconds") if e.get("endSeconds") is not None else s0)
        t_label = f"[{_fmt_time(s0)}-{_fmt_time(s1)}]" if src == "ocr" and s1 > s0 + 0.5 else f"[{_fmt_time(s0)}]"
        lines.append(f"{t_label} ({src}) {txt}")
        kept += 1

    compact_path = rev_dir / "timeline_compact.txt"
    compact_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    input_refs = [{"path": str(meta_path), "sha256": sha256_file(meta_path)}]
    if tl_path.is_file():
        input_refs.append({"path": str(tl_path), "sha256": sha256_file(tl_path)})
    if cc_path.is_file():
        input_refs.append({"path": str(cc_path), "sha256": sha256_file(cc_path)})

    members_only = bool(col_st.get("membersOnly"))
    status = "complete" if (members_only or kept > 0) else "partial"
    policy_refs = [{"path": str(SOURCE_POLICY), "sha256": sha256_file(SOURCE_POLICY)}] if SOURCE_POLICY.is_file() else []

    env = {
        "schemaVersion": 1,
        "runId": run_id,
        "contentId": vid,
        "stage": "evidence",
        "status": status,
        "membersOnly": members_only,
        "inputRefs": input_refs,
        "policyRefs": policy_refs,
        "coverage": {
            "durationSeconds": meta.get("durationSeconds", 0),
            "timelineDurationSeconds": tl.get("durationSeconds", 0),
            "timedSources": tl.get("sources", {}),
            "creatorCommentsStatus": cc.get("status", "missing"),
            "creatorCommentsCoverage": cc.get("coverage", {}),
            "creatorCommentsCount": len(comments),
            "rawEventCount": len(events),
            "compactedEventCount": kept,
            "filteredStaticWatermarks": static_watermarks,
            "compactTimelinePath": str(compact_path),
            "compactTimelineSha256": sha256_file(compact_path),
        },
        "metadata": {
            "videoId": vid,
            "title": meta.get("title", ""),
            "url": meta.get("url", ""),
            "publishedAt": meta.get("publishedAt"),
            "durationSeconds": meta.get("durationSeconds", 0),
            "channelId": meta.get("channelId"),
            "channelName": meta.get("channelName"),
            "playlists": meta.get("playlists", []),
        },
        "creatorComments": comments,
        "issues": [] if status == "complete" else ["no_timed_events_collected"],
        "counts": {"rawEvents": len(events), "compactedEvents": kept, "creatorComments": len(comments)},
        "nextAction": "skip_members_only" if members_only else "extract_candidates",
    }
    write_json_atomic(rev_dir / "01-evidence.json", env)
    return status, kept


def cmd_build_evidence(args):
    plan = load_workspace_plan(args.workspaces, args.videos)
    run_id = args.run_id or default_run_id(plan["ws_ids"])
    ok = sum(1 for vid in plan["ordered_vids"] if build_evidence_one(plan, vid, run_id)[0] == "complete")
    print(f"DONE build-evidence: {ok}/{len(plan['ordered_vids'])} complete")


def allocate_candidate_id(registry, anchor):
    if anchor in registry:
        return registry[anchor]
    existing_vals = set(registry.values())
    cid = "C-" + hashlib.sha256(anchor.encode("utf-8")).hexdigest()[:12]
    n = 1
    while cid in existing_vals:
        cid = "C-" + hashlib.sha256(f"{anchor}#{n}".encode("utf-8")).hexdigest()[:12]
        n += 1
    registry[anchor] = cid
    return cid


def cmd_stamp_ids(args):
    plan = load_workspace_plan(args.workspaces, args.videos)
    run_id = args.run_id or default_run_id(plan["ws_ids"])

    registry = {}
    for ws_id in plan["ws_ids"]:
        mp = plan["ws_paths"][ws_id] / "review" / "manifest.json"
        if mp.is_file():
            registry.update(read_json(mp).get("candidateIdRegistry") or {})

    total_cands = 0
    missing, invalid = [], []
    for vid in plan["ordered_vids"]:
        cp = review_dir_for(plan, vid) / "02-candidates.json"
        if not cp.is_file():
            missing.append(vid)
            continue
        try:
            data = read_json(cp)
        except Exception as exc:
            invalid.append((vid, str(exc)))
            continue
        recs = data.get("records") or []
        seen_anchors = {}
        for rec in recs:
            raw_anchor = rec.get("anchor") or f"{vid}:{rec.get('sceneStartSeconds')}:{rec.get('observedName')}"
            if raw_anchor in seen_anchors:
                seen_anchors[raw_anchor] += 1
                anchor = f"{raw_anchor}#{seen_anchors[raw_anchor]}"
            else:
                seen_anchors[raw_anchor] = 1
                anchor = raw_anchor
            rec["anchor"] = anchor
            if rec.get("candidateId") and rec["candidateId"] in registry.values():
                registry.setdefault(anchor, rec["candidateId"])
            else:
                rec["candidateId"] = allocate_candidate_id(registry, anchor)
            total_cands += 1
        data["counts"] = {"candidates": len(recs), "excluded": len(data.get("excludedMentions") or [])}
        write_json_atomic(cp, data)

    for ws_id in plan["ws_ids"]:
        info = plan["ws_infos"][ws_id]
        ws_vids = set(plan["ws_video_lists"][ws_id])
        ws_reg = {k: v for k, v in registry.items() if k.split(":", 1)[0] in ws_vids}
        mp = plan["ws_paths"][ws_id] / "review" / "manifest.json"
        mp.parent.mkdir(parents=True, exist_ok=True)
        existing_manifest = read_json(mp) if mp.is_file() else {}
        manifest = {
            "schemaVersion": 1,
            "runId": run_id,
            "type": info.get("type", "playlist"),
            "id": ws_id,
            "title": info.get("title", ""),
            "url": info.get("url", ""),
            "channel": info.get("channel"),
            "scope": {
                "destinationFocus": args.destination_focus or DEFAULT_DESTINATION_FOCUS,
                "videoCount": len(ws_vids),
            },
            "userDecisions": existing_manifest.get("userDecisions") or {},
            "candidateIdRegistry": ws_reg,
        }
        write_json_atomic(mp, manifest)

    print(
        f"DONE stamp-ids: stamped {len(plan['ordered_vids']) - len(missing) - len(invalid)}/{len(plan['ordered_vids'])} "
        f"videos (total_candidates={total_cands})"
    )
    if missing:
        print(f"MISSING 02-candidates.json: {missing}")
    if invalid:
        print(f"INVALID JSON: {invalid}")


def search_places_candidates(key, text, page_size=5, location_bias=None, bias_radius=500.0):
    body = {"textQuery": text, "languageCode": "ko", "pageSize": page_size}
    if location_bias is not None:
        lat, lng = location_bias
        body["locationBias"] = {
            "circle": {
                "center": {"latitude": float(lat), "longitude": float(lng)},
                "radius": float(bias_radius),
            }
        }
    status, response = http_json(
        "POST",
        PLACES,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
        body=body,
    )
    if status != 200:
        return None, f"HTTP {status}: {str(response)[:200]}"
    places = (response or {}).get("places") or []
    if not places:
        return None, "no result"
    return [normalize_place(p) for p in places[:page_size]], None


def match_places_one(rev_dir, vid, key, *, force=False, searcher=search_places_candidates, map_resolver=resolve_short_map_url, sleep_sec=0.12):
    id_path = rev_dir / "03-identities.json"
    if not id_path.is_file():
        return "missing_03", 0, 0, 0

    identities = read_json(id_path)
    out_path = rev_dir / "04-matches.json"
    existing_by_cid = {}
    if out_path.is_file() and not force:
        prev = read_json(out_path)
        for rec in prev.get("records") or []:
            if rec.get("candidateId") and rec.get("identityRevision"):
                existing_by_cid[(rec["candidateId"], rec["identityRevision"])] = rec

    records = []
    n_accepted = n_held = n_skipped = 0

    for rec in identities.get("records") or []:
        cid = rec["candidateId"]
        irev = rec.get("identityRevision") or ""
        decision = rec.get("decision")
        if decision != "ready":
            records.append({
                "candidateId": cid,
                "identityRevision": irev,
                "decision": "skipped_not_ready",
                "upstreamDecision": decision,
                "query": None,
                "mapsMeta": None,
                "rawCandidates": [],
                "chosen": None,
                "rationale": f"upstream identity decision is {decision}",
                "warnings": [],
            })
            n_skipped += 1
            continue

        cached = existing_by_cid.get((cid, irev))
        if cached and cached.get("decision") in ("accepted", "held", "rejected"):
            records.append(cached)
            n_accepted += int(cached["decision"] == "accepted")
            n_held += int(cached["decision"] != "accepted")
            continue

        lt = rec.get("lookupTarget") or {}
        premises = rec.get("premises") or {}
        name = lt.get("name") or rec.get("resolvedName") or ""
        native_name = lt.get("nativeName") or rec.get("nativeName")
        aliases = list(lt.get("aliases") or rec.get("aliases") or [])
        area = lt.get("area") or premises.get("area") or ""
        address = lt.get("address") or premises.get("address") or ""
        branch = lt.get("branch") or premises.get("branch") or ""
        maps_link = lt.get("mapsLink") or premises.get("mapsLink")
        category = rec.get("category") or ""

        maps_meta = None
        expected_cid = None
        location_bias = None
        if maps_link and any(d in str(maps_link).lower() for d in ("google.com/maps", "maps.app.goo.gl", "goo.gl/maps")):
            maps_meta = map_resolver(maps_link)
            expected_cid = (maps_meta or {}).get("cid")
            location_bias = (maps_meta or {}).get("coords")

        query = lt.get("query") or " ".join(x for x in (native_name or name, branch, area) if x).strip()
        fallback_query = lt.get("fallbackQuery") or " ".join(x for x in (name, address or area) if x).strip()

        raw_candidates, err = searcher(
            key, query, page_size=5, location_bias=location_bias,
            bias_radius=300.0 if location_bias else 500.0,
        )
        if sleep_sec:
            time.sleep(sleep_sec)
        used_query = query

        if (err or not raw_candidates) and fallback_query and fallback_query != query:
            raw_candidates, err = searcher(
                key, fallback_query, page_size=5, location_bias=location_bias,
                bias_radius=300.0 if location_bias else 500.0,
            )
            if sleep_sec:
                time.sleep(sleep_sec)
            used_query = fallback_query

        if err or not raw_candidates:
            records.append({
                "candidateId": cid,
                "identityRevision": irev,
                "decision": "held",
                "query": used_query,
                "mapsMeta": maps_meta,
                "rawCandidates": [],
                "chosen": None,
                "rationale": f"Places Text Search returned no result: {err}",
                "warnings": [f"places_lookup_failed: {err}"],
            })
            n_held += 1
            continue

        all_aliases = list(dict.fromkeys([a for a in ([native_name] + aliases + [name]) if a]))
        chosen = pick_best_candidate(
            raw_candidates,
            name=name,
            aliases=all_aliases,
            area=area,
            category=category,
            expected_cid=expected_cid,
        )

        warnings = []
        if expected_cid:
            got_cid = extract_maps_cid(chosen.get("googleMapsUri"))
            if got_cid != str(expected_cid):
                warnings.append(f"creator_cid_mismatch: expected={expected_cid} got={got_cid}")

        w = venue_warning(name, chosen.get("displayName") or "", area, chosen.get("address") or "", all_aliases)
        if w:
            warnings.append(w)
        if is_non_venue_place(chosen):
            warnings.append(f"non_venue_types: {chosen.get('types')}")
        if chosen.get("businessStatus") == "CLOSED_PERMANENTLY":
            warnings.append("business_status_closed_permanently")
        elif chosen.get("businessStatus") == "CLOSED_TEMPORARILY":
            warnings.append("business_status_closed_temporarily")

        hard_warnings = [x for x in warnings if not x.startswith("business_status_")]
        match_decision = "accepted" if not hard_warnings else "held"
        n_accepted += int(match_decision == "accepted")
        n_held += int(match_decision != "accepted")

        records.append({
            "candidateId": cid,
            "identityRevision": irev,
            "decision": match_decision,
            "query": used_query,
            "mapsMeta": maps_meta,
            "rawCandidates": raw_candidates,
            "chosen": chosen,
            "rationale": (
                f"clean Places match ({chosen.get('displayName')})"
                if match_decision == "accepted"
                else f"held for review due to warnings: {'; '.join(hard_warnings)}"
            ),
            "warnings": warnings,
        })

    policy_refs = [{"path": str(GEO_POLICY), "sha256": sha256_file(GEO_POLICY)}] if GEO_POLICY.is_file() else []
    envelope = {
        "schemaVersion": 1,
        "runId": identities.get("runId", "workspace-run"),
        "contentId": vid,
        "stage": "map_match",
        "status": "complete",
        "inputRefs": [{"path": str(id_path), "sha256": sha256_file(id_path)}],
        "policyRefs": policy_refs,
        "records": records,
        "issues": [f"{r['candidateId']}: {'; '.join(r['warnings'])}" for r in records if r.get("warnings")],
        "counts": {"total": len(records), "accepted": n_accepted, "held": n_held, "skippedNotReady": n_skipped},
        "nextAction": "independent_review",
    }
    write_json_atomic(out_path, envelope)
    return "complete", n_accepted, n_held, n_skipped


def cmd_match_places(args):
    key = require_api_key()
    plan = load_workspace_plan(args.workspaces, args.videos)
    vids = plan["ordered_vids"]
    done = tot_acc = tot_held = tot_skip = 0
    for idx, vid in enumerate(vids, 1):
        st, acc, held, skip = match_places_one(review_dir_for(plan, vid), vid, key, force=args.force)
        if st == "complete":
            done += 1
            tot_acc += acc
            tot_held += held
            tot_skip += skip
        if idx % 10 == 0 or idx == len(vids):
            print(f"  matched {idx}/{len(vids)}: done={done} accepted={tot_acc} held={tot_held} skipped={tot_skip}", flush=True)
    print(f"DONE match-places: videos={done}/{len(vids)} accepted={tot_acc} held={tot_held} skipped={tot_skip}")


def export_workspace_locations(plan, ws_id):
    ws = plan["ws_paths"][ws_id]
    info = plan["ws_infos"][ws_id]
    videos_out, held_out, excluded_out, missed_out, style_issues, closed_places = [], [], [], [], [], []
    video_entries = (
        info.get("selectedVideos") or []
        if info.get("type") == "playlist"
        else [{"videoId": info.get("id") or ws_id, "title": info.get("title", ""), "position": 0}]
    )

    stats = {
        "workspaceId": ws_id,
        "title": info.get("title", ""),
        "totalVideos": len(video_entries),
        "reviewedVideos": 0,
        "videosWithLocations": 0,
        "verifiedLocations": 0,
        "heldCandidates": 0,
        "excludedCandidates": 0,
        "unknownTimeVerified": 0,
        "closedVerified": 0,
    }

    for v in video_entries:
        vid = v["videoId"]
        rev_path = review_dir_for(plan, vid) / "05-review.json"
        meta_path = run_dir_for(plan, vid) / "metadata.json"
        meta = read_json(meta_path) if meta_path.is_file() else {}
        if not rev_path.is_file():
            continue
        stats["reviewedVideos"] += 1
        rev = read_json(rev_path)

        for mv in rev.get("missedVenues") or []:
            missed_out.append({"videoId": vid, "title": meta.get("title", v.get("title", "")), "missed": mv})

        locs, seen_gids = [], set()
        for r in rev.get("records") or []:
            dec = r.get("decision")
            if dec == "verified":
                gid, lat, lng = r.get("googleMapsId"), r.get("latitude"), r.get("longitude")
                if not gid or lat is None or lng is None:
                    held_out.append({
                        "videoId": vid,
                        "videoTitle": meta.get("title", v.get("title", "")),
                        "candidateId": r.get("candidateId"),
                        "name": r.get("publicName"),
                        "reason": "verified record missing googleMapsId or coordinates (demoted to held)",
                    })
                    stats["heldCandidates"] += 1
                    continue
                if gid in seen_gids:
                    style_issues.append(f"{vid}/{r.get('candidateId')}: duplicate googleMapsId {gid} in same video")
                seen_gids.add(gid)

                ctx = (r.get("publicContext") or "").strip()
                if BANNED_STYLE_RE.search(ctx):
                    style_issues.append(
                        f"{vid}/{r.get('candidateId')} ({r.get('publicName')}): banned style phrase {BANNED_STYLE_RE.findall(ctx)}"
                    )
                if TIMESTAMP_RE.search(ctx):
                    style_issues.append(f"{vid}/{r.get('candidateId')} ({r.get('publicName')}): inline timestamp in publicContext")

                ts = r.get("sceneStartSeconds")
                url = f"https://www.youtube.com/watch?v={vid}&t={int(ts)}" if ts is not None else f"https://www.youtube.com/watch?v={vid}"
                if ts is None:
                    stats["unknownTimeVerified"] += 1

                is_closed = bool(r.get("isClosed"))
                if is_closed:
                    stats["closedVerified"] += 1
                    closed_places.append({
                        "videoId": vid,
                        "name": r.get("publicName"),
                        "googleMapsId": gid,
                        "address": r.get("verifiedAddress") or r.get("googleAddress"),
                        "auditNotes": r.get("auditNotes"),
                    })

                loc_obj = {
                    "candidateId": r.get("candidateId"),
                    "name": r.get("publicName"),
                    "category": (r.get("category") or "OTHER").upper(),
                    "placeCategory": (r.get("category") or "OTHER").upper(),
                    "address": r.get("verifiedAddress") or r.get("googleAddress") or "",
                    "latitude": float(lat),
                    "longitude": float(lng),
                    "googleMapsId": gid,
                    "googleMapsUri": r.get("googleMapsUri"),
                    "types": r.get("types") or [],
                    "isClosed": is_closed,
                    "businessStatus": r.get("businessStatus"),
                    "source": "verified_review",
                    "videoUrlWithTimestamp": url,
                    "description": ctx,
                    "provenance": {
                        "googlePlaceName": r.get("googleDisplayName"),
                        "googleAddress": r.get("googleAddress"),
                        "identityRevision": r.get("identityRevision"),
                        "auditNotes": r.get("auditNotes"),
                    },
                }
                if ts is not None:
                    loc_obj["timestamp"] = int(ts)
                locs.append(loc_obj)
                stats["verifiedLocations"] += 1
            elif dec == "held":
                stats["heldCandidates"] += 1
                held_out.append({
                    "videoId": vid,
                    "videoTitle": meta.get("title", v.get("title", "")),
                    "candidateId": r.get("candidateId"),
                    "name": r.get("publicName"),
                    "sceneStartSeconds": r.get("sceneStartSeconds"),
                    "reason": r.get("holdReason") or r.get("auditNotes"),
                })
            else:
                stats["excludedCandidates"] += 1
                excluded_out.append({
                    "videoId": vid,
                    "videoTitle": meta.get("title", v.get("title", "")),
                    "candidateId": r.get("candidateId"),
                    "name": r.get("publicName"),
                    "mergedInto": r.get("mergedInto"),
                    "reason": r.get("excludeReason") or r.get("auditNotes"),
                })

        if locs:
            stats["videosWithLocations"] += 1
        videos_out.append({
            "videoId": vid,
            "position": v.get("position"),
            "title": meta.get("title", v.get("title", "")),
            "concept": rev.get("concept") or "",
            "playlists": meta.get("playlists") or plan["playlists_by_vid"].get(vid) or [],
            "locations": locs,
        })

    export_doc = {
        "playlistId": ws_id if info.get("type") == "playlist" else None,
        "workspaceId": ws_id,
        "title": info.get("title", ""),
        "url": info.get("url", ""),
        "stats": stats,
        "videos": videos_out,
        "heldLocations": held_out,
        "excludedLocations": excluded_out,
        "missedVenues": missed_out,
        "closedPlaces": closed_places,
    }
    write_json_atomic(ws / "locations.json", export_doc)
    return export_doc, style_issues


def cmd_export_locations(args):
    plan = load_workspace_plan(args.workspaces)
    all_issues = []
    for ws_id in plan["ws_ids"]:
        doc, style_issues = export_workspace_locations(plan, ws_id)
        print(f"\n=== {ws_id} ({doc['title']}) ===")
        print(json.dumps(doc["stats"], ensure_ascii=False, indent=2))
        if doc["missedVenues"]:
            print(f"MISSED VENUES ({len(doc['missedVenues'])}):")
            for m in doc["missedVenues"]:
                print(" ", m)
        if style_issues:
            all_issues.extend(style_issues)
            print(f"STYLE/DUP ISSUES ({len(style_issues)}):")
            for s in style_issues[:30]:
                print(" ", s)
    if args.strict and all_issues:
        sys.exit(2)


def cmd_sync_closures(args):
    base_url = LOCAL_SERVER if args.local else PROD_SERVER
    api = AdminApiClient(base_url=base_url)
    plan = load_workspace_plan(args.workspaces)

    closed_gids = {}
    for ws_id in plan["ws_ids"]:
        loc_path = plan["ws_paths"][ws_id] / "locations.json"
        doc = read_json(loc_path)
        for c in doc.get("closedPlaces") or []:
            gid = c.get("googleMapsId")
            if gid:
                closed_gids[gid] = c.get("name")

    sunrei_ids = [s.strip() for s in args.sunreis.split(",") if s.strip()]
    place_ids_to_close = {}
    print(f"SERVER: {base_url} | Target closed googleMapsIds from locations.json: {len(closed_gids)}")
    for sid in sunrei_ids:
        sr = api.request("GET", f"/admin/sunreis/{sid}")
        spots = sr.get("spots") or []
        imgs = sr.get("images") or []
        img_summary = [
            [(v.get("width"), v.get("height"), (v.get("url") or "")[:60]) for v in (grp.get("images") or [])]
            for grp in imgs
        ]
        print(
            f"SUNREI {sid}: title={sr.get('title')!r} publishedAt={sr.get('publishedAt')} "
            f"spots={len(spots)} coverGroups={len(imgs)}"
        )
        if img_summary:
            print(f"  coverVariants: {img_summary[0]}")
        for sp in spots:
            pl = sp.get("place") or {}
            gid = pl.get("googleMapsId")
            if gid in closed_gids and pl.get("id"):
                place_ids_to_close[pl["id"]] = (pl.get("name"), gid, pl.get("isClosed"))

    print(f"Matched Places to mark isClosed=true: {len(place_ids_to_close)}/{len(closed_gids)}")
    for pid, (pname, gid, cur) in sorted(place_ids_to_close.items()):
        if cur:
            print(f"  [already closed] {pid} {pname} ({gid})")
            continue
        if not args.commit:
            print(f"  [dry-run] would PATCH {pid} {pname} ({gid}) -> isClosed=true")
            continue
        patched = api.request("PATCH", f"/admin/places/{pid}", body={"isClosed": True})
        print(f"  [patched] {pid} {patched.get('name')} isClosed={patched.get('isClosed')}")

    if args.commit:
        verified_closed = 0
        for sid in sunrei_ids:
            sr = api.request("GET", f"/admin/sunreis/{sid}")
            for sp in sr.get("spots") or []:
                pl = sp.get("place") or {}
                if pl.get("id") in place_ids_to_close and pl.get("isClosed") is True:
                    verified_closed += 1
        print(f"POST-PATCH VERIFICATION: {verified_closed} spot references verified isClosed=true across {len(sunrei_ids)} Sunrei(s)")


def cmd_status(args):
    plan = load_workspace_plan(args.workspaces, args.videos)
    stages = ["01-evidence.json", "02-candidates.json", "03-identities.json", "04-matches.json", "05-review.json"]
    done = {s: [] for s in stages}
    missing = {s: [] for s in stages}
    tracks_ready = 0
    for vid in plan["ordered_vids"]:
        st_path = run_dir_for(plan, vid) / "collection_status.json"
        if st_path.is_file() and read_json(st_path).get("status") in ("ready", "skipped_members_only"):
            tracks_ready += 1
        rev_dir = review_dir_for(plan, vid)
        for s in stages:
            p = rev_dir / s
            ok = False
            if p.is_file():
                try:
                    j = read_json(p)
                    ok = j.get("status") == "complete" and j.get("contentId") == vid
                except Exception:
                    ok = False
            (done[s] if ok else missing[s]).append(vid)

    total = len(plan["ordered_vids"])
    print(f"Workspaces: {plan['ws_ids']} | Unique videos: {total} | Tracks ready: {tracks_ready}/{total}")
    for s in stages:
        print(f"  {s:22s}: done={len(done[s]):3d}/{total}  missing={len(missing[s]):3d}")
    if args.list_missing:
        for s in stages:
            if missing[s]:
                print(f"  missing {s}: {missing[s]}")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_find = sub.add_parser("find-playlists", help="Find channel playlists containing the given videos")
    p_find.add_argument("videos", nargs="+", help="YouTube video IDs or URLs")
    p_find.add_argument("--extra-channel", action="append", help="Additional channel ID to inspect")
    p_find.add_argument("--all", action="store_true", help="Print all channel playlists, not only matches")
    p_find.set_defaults(func=cmd_find_playlists)

    p_db = sub.add_parser("check-db", help="Inspect Sunrei Sources, tags, and YouTube channel resources")
    p_db.add_argument("--channel", help="YouTube channel ID (UC...)")
    p_db.add_argument("--query", help="Optional Source name search query")
    p_db.add_argument("--local", action="store_true", help="Target local server (default: prod)")
    p_db.set_defaults(func=cmd_check_db)

    p_meta = sub.add_parser("fetch-metadata", help="Fetch full video metadata and creator comments")
    p_meta.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_meta.add_argument("--videos", help="Comma-separated video ID subset")
    p_meta.add_argument("--max-thread-pages", type=int, default=5)
    p_meta.add_argument("--max-reply-pages", type=int, default=5)
    p_meta.add_argument("--force-comments", action="store_true")
    p_meta.set_defaults(func=cmd_fetch_metadata)

    p_tr = sub.add_parser("collect-tracks", help="Collect captions, MLX Whisper, Apple Vision OCR, and timelines")
    p_tr.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_tr.add_argument("--videos", help="Comma-separated video ID subset")
    p_tr.add_argument("--ocr-interval", type=float, default=2.0)
    p_tr.add_argument("--long-ocr-interval", type=float, default=4.0)
    p_tr.add_argument("--ocr-workers", type=int, default=3)
    p_tr.add_argument("--whisper-mode", choices=["always", "missing_or_auto", "missing_only", "never"], default="missing_or_auto")
    p_tr.add_argument("--whisper-model", default="mlx-community/whisper-large-v3-turbo")
    p_tr.add_argument("--whisper-language", default="ko")
    p_tr.add_argument("--caption-min-delay", type=float, default=60.0)
    p_tr.add_argument("--caption-max-delay", type=float, default=72.0)
    p_tr.add_argument("--manual-captions-only", action="store_true")
    p_tr.add_argument("--skip-captions", action="store_true")
    p_tr.add_argument("--force", action="store_true")
    p_tr.set_defaults(func=cmd_collect_tracks)

    p_ev = sub.add_parser("build-evidence", help="Build 01-evidence.json and timeline_compact.txt")
    p_ev.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_ev.add_argument("--videos", help="Comma-separated video ID subset")
    p_ev.add_argument("--run-id", help="Run identifier stamped into 01-evidence.json")
    p_ev.set_defaults(func=cmd_build_evidence)

    p_id = sub.add_parser("stamp-ids", help="Validate 02-candidates.json and stamp stable candidateIds + manifest.json")
    p_id.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_id.add_argument("--videos", help="Comma-separated video ID subset")
    p_id.add_argument("--run-id", help="Run identifier")
    p_id.add_argument("--destination-focus", help="Scope destination focus description")
    p_id.set_defaults(func=cmd_stamp_ids)

    p_mp = sub.add_parser("match-places", help="Match ready 03-identities.json entries via Google Places API")
    p_mp.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_mp.add_argument("--videos", help="Comma-separated video ID subset")
    p_mp.add_argument("--force", action="store_true")
    p_mp.set_defaults(func=cmd_match_places)

    p_ex = sub.add_parser("export-locations", help="Export verified 05-review.json records to locations.json")
    p_ex.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_ex.add_argument("--strict", action="store_true", help="Exit non-zero if style or duplicate issues exist")
    p_ex.set_defaults(func=cmd_export_locations)

    p_sc = sub.add_parser("sync-closures", help="Verify created Sunreis and patch confirmed closed Places")
    p_sc.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_sc.add_argument("--sunreis", required=True, help="Comma-separated Sunrei IDs to inspect")
    p_sc.add_argument("--local", action="store_true", help="Target local server (default: prod)")
    p_sc.add_argument("--commit", action="store_true", help="Apply PATCH /admin/places/{id} isClosed=true")
    p_sc.set_defaults(func=cmd_sync_closures)

    p_st = sub.add_parser("status", help="Show per-stage completion summary across workspaces")
    p_st.add_argument("workspaces", nargs="+", help="Workspace ID(s) or path(s)")
    p_st.add_argument("--videos", help="Comma-separated video ID subset")
    p_st.add_argument("--list-missing", action="store_true")
    p_st.set_defaults(func=cmd_status)

    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
