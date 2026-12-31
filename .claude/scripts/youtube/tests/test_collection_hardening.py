"""Offline tests for video-analysis backend collection, multi-candidate geocoding, OCR compaction, and review export."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

import export_reviewed_locations
import extract_locations_headless as extractor
import geocode
import location_workflow
import preview_review
import renew_playlists
import structured_agent
from video_analysis_plugin import skill_directory


class CollectionHardeningTests(unittest.TestCase):
    def test_vendored_transcribe_sanitizes_nan_and_inf(self):
        script = skill_directory() / "scripts" / "transcribe.py"
        sys.path.insert(0, str(script.parent))
        spec = importlib.util.spec_from_file_location("vendored_transcribe", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        prepared = mod.prepare_transcript(
            {
                "language": "ko",
                "segments": [{"start": 0.0, "end": 1.0, "text": "노뜨르", "avg_logprob": float("nan")}],
            },
            "mlx-community/whisper-large-v3-mlx",
            engine_version="0.4.3",
        )
        encoded = json.dumps(prepared, allow_nan=False)
        self.assertIsNone(json.loads(encoded)["segments"][0]["avg_logprob"])

    def test_make_prompt_compacts_repeated_ocr_while_preserving_speech(self):
        timeline = {
            "sources": {"whisper": {"status": "ready"}, "ocr": {"status": "ready"}},
            "durationSeconds": 10.0,
            "events": [
                {"source": "whisper", "startSeconds": 0.0, "endSeconds": 2.0, "text": "아사달입니다"},
                {"source": "ocr", "startSeconds": 0.0, "endSeconds": 0.0, "text": "비밀이야"},
                {"source": "ocr", "startSeconds": 1.0, "endSeconds": 1.0, "text": "비밀이야"},
                {"source": "ocr", "startSeconds": 2.0, "endSeconds": 2.0, "text": "비밀이야"},
                {"source": "ocr", "startSeconds": 2.0, "endSeconds": 2.0, "text": "아사달"},
                {"source": "ocr", "startSeconds": 3.0, "endSeconds": 3.0, "text": "아사달"},
            ],
        }
        metadata = {"videoId": "eIlzpWJLcRo", "title": "아사달", "description": "", "channelId": "ch"}
        prompt = extractor.make_prompt(metadata, timeline, 0.0, 10.0)
        payload = json.loads(prompt.split("## Input Data\n\n", 1)[1])
        events = payload["timeline"]["events"]
        self.assertEqual(
            [(e["source"], e["startSeconds"], e["endSeconds"], e["text"]) for e in events],
            [
                ("whisper", 0.0, 2.0, "아사달입니다"),
                ("ocr", 0.0, 2.0, "비밀이야"),
                ("ocr", 2.0, 3.0, "아사달"),
            ],
        )
        # Default timeline_window stays lossless for existing callers.
        self.assertEqual(len(extractor.timeline_window(timeline, 0.0, 10.0)), 6)

    def test_video_analysis_backend_downloads_once_cleans_media_and_caches(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "vid123"
            run_dir.mkdir()
            downloads = []

            def fake_download(directory, url, timeout=1800):
                downloads.append(url)
                src = directory / "source"
                src.mkdir(parents=True, exist_ok=True)
                media = src / "vid123.mp4"
                media.write_bytes(b"fake-video")
                return media

            def fake_run_checked(command, timeout):
                cmd_str = " ".join(command)
                if "transcribe.py" in cmd_str:
                    asr_out = Path(command[command.index("--model") - 1])
                    asr_out.write_text(json.dumps({
                        "language": "ko",
                        "model": "mlx-community/whisper-large-v3-mlx",
                        "engine": "mlx-whisper",
                        "segments": [{"start": 1.0, "end": 3.0, "text": "예미헌입니다"}],
                    }), encoding="utf-8")
                elif command[0] == "ffmpeg":
                    frames_dir = Path(command[-1]).parent
                    (frames_dir / "0000001.jpg").write_bytes(b"jpg")
                elif command[0] == "swift":
                    ocr_out = Path(command[4])
                    ocr_out.write_text(
                        json.dumps({
                            "time": 2.0,
                            "frame": "0000001.jpg",
                            "lines": [{"text": "예미헌", "confidence": 0.95, "x": 0.4, "y": 0.5, "width": 0.2, "height": 0.05}],
                        }) + "\n",
                        encoding="utf-8",
                    )

            metadata = {"videoId": "vid123", "url": "https://www.youtube.com/watch?v=vid123"}
            config = {
                "backend": "video-analysis",
                "captions": True,
                "audio": True,
                "videoOcr": True,
                "whisperModel": "mlx-community/whisper-large-v3-mlx",
                "ocrLanguages": ["ko", "ja", "en-US"],
                "ocrIntervalSeconds": 1.0,
            }
            with patch.object(renew_playlists, "attempt_json", return_value={"videoId": "vid123", "error": "HTTP 429"}), \
                 patch.object(renew_playlists, "download_video_media", side_effect=fake_download), \
                 patch.object(renew_playlists, "run_checked", side_effect=fake_run_checked):
                first = renew_playlists.collect_evidence(run_dir, metadata, config)
                second = renew_playlists.collect_evidence(run_dir, metadata, config)

            self.assertEqual(len(downloads), 1, "Media should download once and reuse StageStore cache on retry")
            self.assertFalse((run_dir / "source").exists(), "Temporary source directory must be cleaned")
            self.assertFalse((run_dir / "ocr-frames").exists(), "Temporary OCR frames must be cleaned")
            self.assertEqual(first["captions"]["error"], "HTTP 429")
            self.assertEqual(first["audio"]["segments"][0]["text"], "예미헌입니다")
            self.assertEqual(first["onscreen"]["segments"][0]["text"], "예미헌")
            self.assertEqual(first["onscreen"]["segments"][0]["boundingBox"]["x"], 0.4)
            self.assertEqual(second["audio"], first["audio"])
            self.assertEqual(second["onscreen"], first["onscreen"])
            self.assertEqual(renew_playlists.vision_ocr_languages(["ko", "ja", "en-US"]), ["ko-KR", "ja-JP", "en-US"])

    def test_video_analysis_backend_preserves_members_only_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "member1"
            run_dir.mkdir()
            metadata = {"videoId": "member1", "url": "https://www.youtube.com/watch?v=member1"}
            config = {"backend": "video-analysis", "captions": False, "audio": True, "videoOcr": True}
            with patch.object(
                renew_playlists,
                "download_video_media",
                side_effect=RuntimeError("Join this channel to get access to members-only content"),
            ):
                evidence = renew_playlists.collect_evidence(run_dir, metadata, config)
            self.assertTrue(renew_playlists.is_members_only(evidence))

    def test_download_video_media_falls_back_to_mweb_on_bot_challenge_and_uses_yt_dlp_default(self):
        with patch.object(renew_playlists.shutil, "which", return_value=None):
            cmd = renew_playlists.yt_dlp_command(Path("/tmp/%(id)s.%(ext)s"), "https://www.youtube.com/watch?v=abc")
            self.assertIn("yt-dlp[default]", cmd)

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "bot1"
            run_dir.mkdir()
            calls = []

            def fake_which(binary):
                return {"yt-dlp": "/usr/local/bin/yt-dlp", "deno": None, "node": "/usr/local/bin/node"}.get(binary)

            def fake_run(command, **kwargs):
                calls.append(command)
                if len(calls) == 1:
                    return renew_playlists.subprocess.CompletedProcess(
                        command,
                        1,
                        stdout="",
                        stderr="ERROR: [youtube] bot1: Sign in to confirm you're not a bot",
                    )
                media = run_dir / "source" / "bot1.mp4"
                media.write_bytes(b"mweb-360p")
                return renew_playlists.subprocess.CompletedProcess(command, 0, stdout=f"{media}\n", stderr="")

            with patch.object(renew_playlists.shutil, "which", side_effect=fake_which), \
                 patch.object(renew_playlists.subprocess, "run", side_effect=fake_run):
                downloaded = renew_playlists.download_video_media(run_dir, "https://www.youtube.com/watch?v=bot1")

            self.assertTrue(downloaded.is_file())
            self.assertEqual(len(calls), 2)
            self.assertIn("youtube:player_client=mweb", calls[1])
            self.assertIn("node", calls[1])

            member_calls = []

            def fake_member_run(command, **kwargs):
                member_calls.append(command)
                return renew_playlists.subprocess.CompletedProcess(
                    command,
                    1,
                    stdout="",
                    stderr="ERROR: Join this channel to get access to members-only content",
                )

            with patch.object(renew_playlists.shutil, "which", side_effect=fake_which), \
                 patch.object(renew_playlists.subprocess, "run", side_effect=fake_member_run):
                with self.assertRaisesRegex(RuntimeError, "members-only"):
                    renew_playlists.download_video_media(Path(tmp) / "mem2", "https://www.youtube.com/watch?v=mem2")
            self.assertEqual(len(member_calls), 1)

    def test_geocode_extracts_cids_filters_non_venues_and_selects_exact_match(self):
        self.assertEqual(
            geocode.extract_maps_cid("https://maps.google.com/?cid=13314279423838443769&g_mp=abc"),
            "13314279423838443769",
        )
        self.assertEqual(
            geocode.extract_maps_cid("https://www.google.com/maps/place/Snax+Cafe/data=!4m7!3m6!1s0x4887c78e37a057df:0xb8c5d2980a2ed8f9"),
            "13314279423838443769",
        )
        # CID chooses the exact Snax Cafe branch even when another branch comes first.
        snax_candidates = [
            {"displayName": "Snax Cafe", "address": "118 Buccleuch St", "googleMapsId": "other",
             "googleMapsUri": "https://maps.google.com/?cid=5132123998061633710", "types": ["cafe"], "businessStatus": "OPERATIONAL"},
            {"displayName": "Snax Cafe", "address": "15-17 W Register St", "googleMapsId": "exact",
             "googleMapsUri": "https://maps.google.com/?cid=13314279423838443769", "types": ["cafe"], "businessStatus": "OPERATIONAL"},
        ]
        chosen = geocode.pick_best_candidate(snax_candidates, name="Snax Cafe", expected_cid="13314279423838443769")
        self.assertEqual(chosen["googleMapsId"], "exact")

        # Multi-venue complex: picks 예미헌 (restaurant) over 바랑재 (hotel).
        complex_candidates = [
            {"displayName": "바랑재", "address": "대한민국 강원특별자치도 평창군 대관령면 올림픽로 1169",
             "googleMapsId": "hotel-id", "types": ["hotel", "lodging"], "businessStatus": "OPERATIONAL"},
            {"displayName": "예미헌", "address": "대한민국 강원특별자치도 평창군 대관령면 올림픽로 1169",
             "googleMapsId": "rest-id", "types": ["restaurant", "food"], "businessStatus": "OPERATIONAL"},
        ]
        chosen_yemiheon = geocode.pick_best_candidate(
            complex_candidates, name="예미헌", area="강원 평창군", category="restaurant",
        )
        self.assertEqual(chosen_yemiheon["googleMapsId"], "rest-id")

        # Filters out bus_stop and bare premise noise.
        noisy_candidates = [
            {"displayName": "남산그랜드하얏트호텔", "address": "대한민국 서울특별시",
             "googleMapsId": "bus-id", "types": ["bus_stop", "transit_stop"], "businessStatus": "OPERATIONAL"},
            {"displayName": "그랜드 하얏트 서울", "address": "서울특별시 그랜드 하얏트 서울",
             "googleMapsId": "premise-id", "types": ["premise", "street_address"], "businessStatus": None},
            {"displayName": "Grand Hyatt Seoul", "address": "대한민국 서울특별시 용산구 소월로 322",
             "googleMapsId": "hotel-id", "types": ["resort_hotel", "hotel"], "businessStatus": "OPERATIONAL"},
        ]
        chosen_hyatt = geocode.pick_best_candidate(
            noisy_candidates, name="그랜드 하얏트 서울", aliases=("Grand Hyatt Seoul",), area="서울 용산구", category="lodging",
        )
        self.assertEqual(chosen_hyatt["googleMapsId"], "hotel-id")

    def test_location_workflow_selects_matching_venue_beyond_first_places_hit(self):
        identity = {
            "candidateId": "cand-yemiheon",
            "status": "ready",
            "name": "예미헌",
            "area": "강원 평창군",
            "premises": "올림픽로 1169 바랑재 1동 3층",
        }
        provider_response = {
            "places": [
                {
                    "id": "hotel-id",
                    "displayName": {"text": "바랑재"},
                    "formattedAddress": "대한민국 강원특별자치도 평창군 대관령면 올림픽로 1169",
                    "location": {"latitude": 37.6188, "longitude": 128.6477},
                    "types": ["hotel", "lodging"],
                },
                {
                    "id": "rest-id",
                    "displayName": {"text": "예미헌"},
                    "formattedAddress": "대한민국 강원특별자치도 평창군 대관령면 올림픽로 1169",
                    "location": {"latitude": 37.6188, "longitude": 128.6477},
                    "types": ["restaurant", "food"],
                },
            ]
        }
        accepted = {
            "status": "accepted",
            "nameMatches": True,
            "areaMatches": True,
            "premisesMatches": True,
            "reason": "Exact venue and address match",
        }
        with patch.object(location_workflow, "run_structured", return_value=accepted):
            result = location_workflow.match_identity(identity, "fake-key", lookup=lambda k, q: provider_response)
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["place"]["googleMapsId"], "rest-id")
        self.assertEqual(result["place"]["name"], "예미헌")

    def test_structured_agent_provider_model_env_resolution(self):
        with patch.dict(os.environ, {"STRUCTURED_AGENTS": "codex,claude", "CODEX_MODEL": "gpt-5.4", "CLAUDE_MODEL": "claude-sonnet-4-6", "STRUCTURED_AGENT_MODEL": ""}):
            self.assertEqual(structured_agent.provider_model("codex", explicit_model="cli-model", is_first=True), "cli-model")
            self.assertEqual(structured_agent.provider_model("codex", explicit_model=None, is_first=True), "gpt-5.4")
            self.assertEqual(structured_agent.provider_model("claude", explicit_model="cli-model", is_first=False), "claude-sonnet-4-6")
            self.assertEqual(
                structured_agent.provider_models(),
                {"codex": "gpt-5.4", "claude": "claude-sonnet-4-6"},
            )
        with patch.dict(os.environ, {"STRUCTURED_AGENTS": "codex,claude", "CODEX_MODEL": "", "CLAUDE_MODEL": "", "STRUCTURED_AGENT_MODEL": "shared-model"}):
            self.assertEqual(structured_agent.provider_model("codex", explicit_model=None, is_first=True), "shared-model")
            self.assertIsNone(structured_agent.provider_model("claude", explicit_model=None, is_first=False))
            self.assertEqual(
                structured_agent.provider_models(),
                {"codex": "shared-model", "claude": None},
            )

    def test_export_and_preview_preserve_multiple_playlists_and_held_locations(self):
        review = {
            "runId": "renewal-test",
            "videos": [
                {
                    "videoId": "dkIi-61rVcw",
                    "title": "일본 츠케멘의 정점",
                    "playlistId": "PL-TOKYO",
                    "sunreiId": "SR-TOKYO",
                    "playlists": [
                        {"playlistId": "PL-TOKYO", "title": "Tokyo", "sunreiId": "SR-TOKYO"},
                        {"playlistId": "PL-RAMEN", "title": "라멘 탐닉", "sunreiId": "SR-RAMEN"},
                    ],
                },
                {
                    "videoId": "Gg_M0UPXeWc",
                    "title": "과일모찌 후기",
                    "playlistId": "PL-TOKYO",
                    "sunreiId": "SR-TOKYO",
                },
            ],
            "places": [
                {
                    "candidateId": "cand-1",
                    "videoId": "dkIi-61rVcw",
                    "name": "중화소바 토미타",
                    "decision": "verified-pending-admin-review",
                    "sceneTimeSeconds": 0,
                    "sourceUrl": "https://www.youtube.com/watch?v=dkIi-61rVcw&t=0s",
                    "description": "마쓰도 츠케멘 전문점이다.",
                    "place": {
                        "name": "중화소바 토미타",
                        "address": "Chiba, Matsudo 1339",
                        "latitude": 35.7818,
                        "longitude": 139.9009,
                        "googleMapsId": "ChIJYXI0-PuEGGARXIOhhARUK5A",
                    },
                    "lookupId": "places:ChIJYXI0-PuEGGARXIOhhARUK5A",
                    "sourceCandidateIds": ["cand-1"],
                    "serverRunId": None,
                },
                {
                    "candidateId": "cand-2",
                    "videoId": "Gg_M0UPXeWc",
                    "name": "벤자이텐",
                    "decision": "held-excluded",
                    "sceneTimeSeconds": 0,
                    "sourceUrl": "https://www.youtube.com/watch?v=Gg_M0UPXeWc&t=0s",
                    "description": "지점 미상 및 부정 평가",
                    "place": None,
                    "lookupId": None,
                    "sourceCandidateIds": ["cand-2"],
                    "serverRunId": None,
                },
            ],
        }
        exported = export_reviewed_locations.export_locations(review)
        tomita_vid = next(v for v in exported["videos"] if v["videoId"] == "dkIi-61rVcw")
        self.assertEqual([p["sunreiId"] for p in tomita_vid["playlists"]], ["SR-TOKYO", "SR-RAMEN"])
        self.assertEqual(len(tomita_vid["locations"]), 1)
        self.assertEqual(len(exported["heldLocations"]), 1)
        self.assertEqual(exported["heldLocations"][0]["name"], "벤자이텐")

        page_tomita = preview_review.render_page(review, "cand-1")
        self.assertIn("Tokyo, 라멘 탐닉", page_tomita)
        page_held = preview_review.render_page(review, "cand-2")
        self.assertIn("장소 확인 보류", page_held)

        # Duplicate video entries (one per playlist) merge cleanly in both export and preview.
        duplicate_review = {
            **review,
            "videos": [
                {"videoId": "dkIi-61rVcw", "title": "일본 츠케멘의 정점", "playlistId": "PL-TOKYO", "playlistTitle": "Tokyo", "sunreiId": "SR-TOKYO"},
                {"videoId": "dkIi-61rVcw", "title": "일본 츠케멘의 정점", "playlistId": "PL-RAMEN", "playlistTitle": "라멘 탐닉", "sunreiId": "SR-RAMEN"},
                {"videoId": "Gg_M0UPXeWc", "title": "과일모찌 후기", "playlistId": "PL-TOKYO", "sunreiId": "SR-TOKYO"},
            ],
        }
        dup_exported = export_reviewed_locations.export_locations(duplicate_review)
        dup_tomita = next(v for v in dup_exported["videos"] if v["videoId"] == "dkIi-61rVcw")
        self.assertEqual([p["sunreiId"] for p in dup_tomita["playlists"]], ["SR-TOKYO", "SR-RAMEN"])
        self.assertIn("Tokyo, 라멘 탐닉", preview_review.render_page(duplicate_review, "cand-1"))


if __name__ == "__main__":
    unittest.main()
