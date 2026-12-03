"""Regression tests for collector idempotency, scrubbing, and atomic-write bugs."""

import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

import _common
import codex_headless
import collection_api
import create_sunrei
import geocode
import renew_playlists
import review_transcripts
import update_sunrei_spots
import youtube_playlists


class CodexScrubbingTests(unittest.TestCase):
    def test_scrubbed_environment_hides_instagram_and_facebook_secrets(self):
        secrets = {
            "INSTAGRAM_ACCESS_TOKEN": "ig-secret",
            "INSTAGRAM_USER_ID": "1784140000",
            "INSTAGRAM_EXTRA": "ig-extra",
            "FACEBOOK_APP_SECRET": "fb-secret",
            "FACEBOOK_EXTRA": "fb-extra",
        }
        with patch.dict(os.environ, secrets, clear=False):
            with codex_headless.scrubbed_environment():
                for name in secrets:
                    self.assertNotIn(name, os.environ)
            for name, value in secrets.items():
                self.assertEqual(os.environ.get(name), value)


class ReviewTranscriptsIdempotencyTests(unittest.TestCase):
    def test_unchanged_rerun_preserves_updated_at_and_write_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            source = {
                "videos": [
                    {
                        "videoId": "vid1",
                        "title": "Test",
                        "language": "ko",
                        "source": "whisper",
                        "segments": [{"text": "원문", "start": 0.0, "duration": 2.0}],
                    }
                ]
            }
            (ws / "transcripts.json").write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
            proposal = {
                "agent": "mock",
                "flags": [],
                "corrections": [
                    {
                        "segmentIndex": 0,
                        "originalText": "원문",
                        "correctedText": "교정",
                        "reason": "typo",
                        "confidence": "high",
                        "canonicalEntity": "",
                    }
                ],
            }
            times = iter([
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:01Z",
                "2026-01-01T00:00:02Z",
                "2026-01-01T00:00:03Z",
                "2026-01-02T00:00:00Z",
                "2026-01-02T00:00:01Z",
                "2026-01-02T00:00:02Z",
                "2026-01-02T00:00:03Z",
            ])

            def run_once():
                argv = ["review_transcripts.py", str(ws), "--all", "--chunk-size", "1", "--context", "0"]
                with (
                    patch.object(sys, "argv", argv),
                    patch.object(review_transcripts, "utc_now", side_effect=lambda: next(times)),
                    patch.object(review_transcripts, "run_agent", return_value=proposal),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    review_transcripts.main()

            run_once()
            first_bytes = (ws / "transcript_review.json").read_bytes()
            first_review = json.loads(first_bytes)
            first_key = collection_api.workflow_write_key(
                {"kind": "TRANSCRIPT_REVIEW", "payload": json.dumps(first_review), "params": "{}"},
                "params",
                "workflowWriteKey",
            )

            run_once()
            second_bytes = (ws / "transcript_review.json").read_bytes()
            second_review = json.loads(second_bytes)
            second_key = collection_api.workflow_write_key(
                {"kind": "TRANSCRIPT_REVIEW", "payload": json.dumps(second_review), "params": "{}"},
                "params",
                "workflowWriteKey",
            )

            self.assertEqual(second_review["updatedAt"], first_review["updatedAt"])
            self.assertEqual(second_bytes, first_bytes)
            self.assertEqual(second_key, first_key)


class PlaceInputsAndHttpTests(unittest.TestCase):
    def test_place_inputs_preserves_null_start_seconds_for_metadata_evidence(self):
        candidates = {
            "locations": [
                {
                    "name": "테스트 식당",
                    "evidence": [
                        {"source": "description", "quote": "테스트 식당", "startSeconds": None},
                        {"source": "author_comment", "quote": "주소 안내", "startSeconds": 0},
                        {"source": "ocr", "quote": "테스트 식당", "startSeconds": 0},
                        {"source": "whisper", "quote": "도착", "startSeconds": 12.5},
                    ],
                }
            ]
        }
        [place] = renew_playlists.place_inputs(candidates, None)
        starts = [(ev["source"], ev["startSeconds"]) for ev in place["evidence"]]
        self.assertEqual(
            starts,
            [
                ("description", None),
                ("author_comment", None),
                ("ocr", 0.0),
                ("whisper", 12.5),
            ],
        )

    def test_http_json_catches_incomplete_read(self):
        with patch.object(_common.urllib.request, "urlopen", side_effect=http.client.IncompleteRead(b"part")):
            status, body = _common.http_json("POST", "https://example.invalid/test", body={"a": 1})
        self.assertEqual(status, 0)
        self.assertIn("error", body)

    def test_runner_lock_blocks_concurrent_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / ".renew.lock"
            with renew_playlists.acquire_lock(lock_path):
                with self.assertRaises(RuntimeError):
                    with renew_playlists.acquire_lock(lock_path):
                        pass


class PlaylistResumeAndSpotUpdateTests(unittest.TestCase):
    def test_register_resumes_incomplete_playlist_with_no_sync_yet(self):
        class FakeApi:
            def __init__(self):
                self.upserted = 0
                self.synced = 0

            def get_playlist(self, playlist_id):
                return {"id": playlist_id, "lastSyncedAt": None, "videoCount": 0}

            def upsert_playlist(self, playlist_id, body):
                self.upserted += 1
                return {"id": playlist_id, **body}

            def sync_playlist_videos(self, playlist_id, videos, initial_status=None):
                self.synced += 1
                return {"pendingVideos": [], "addedVideoIds": [], "removedVideoIds": []}

        api = FakeApi()
        remote = {"id": "PL1", "title": "Test", "channelId": "CH1", "channelTitle": "Ch", "videos": []}
        with (
            patch.object(youtube_playlists, "fetch_playlist", return_value=remote),
            patch.object(youtube_playlists, "fetch_video_details", return_value={}),
            patch.object(youtube_playlists, "ensure_playlist_cover", return_value={"status": "unchanged"}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            youtube_playlists.register(api, "key", "PL1", "SR1", "all", True)

        self.assertEqual(api.upserted, 1)
        self.assertEqual(api.synced, 1)

    def test_update_sunrei_spots_preserves_existing_spot_ids(self):
        existing = [
            {
                "id": "SP_KEEP_1",
                "sourceLink": "https://www.youtube.com/watch?v=abc&t=10",
                "place": {"googleMapsId": "ChIJ_1", "latitude": 37.5, "longitude": 127.0},
            },
            {
                "id": "SP_REMOVE",
                "sourceLink": "https://www.youtube.com/watch?v=old",
                "place": {"googleMapsId": "ChIJ_OLD", "latitude": 35.1, "longitude": 129.0},
            },
        ]
        new_spots = [
            {
                "title": "Video 1",
                "sourceLink": "https://www.youtube.com/watch?v=abc&t=10",
                "place": {"googleMapsId": "ChIJ_1", "latitude": 37.5, "longitude": 127.0},
            },
            {
                "title": "Video 2",
                "sourceLink": "https://www.youtube.com/watch?v=def",
                "place": {"googleMapsId": "ChIJ_2", "latitude": 37.6, "longitude": 127.1},
            },
        ]
        merged = update_sunrei_spots.attach_existing_spot_ids(existing, new_spots)
        self.assertEqual(merged[0].get("id"), "SP_KEEP_1")
        self.assertNotIn("id", merged[1])

    def test_build_spots_accepts_equator_zero_latitude(self):
        locs = {
            "videos": [
                {
                    "videoId": "eq1",
                    "title": "Quito",
                    "locations": [
                        {
                            "name": "Mitad del Mundo",
                            "address": "Quito",
                            "latitude": 0.0,
                            "longitude": -78.4558,
                            "googleMapsId": "ChIJ_EQ",
                        }
                    ],
                }
            ]
        }
        spots, skipped = create_sunrei.build_spots(locs, [])
        self.assertEqual(skipped, 0)
        self.assertEqual(len(spots), 1)
        self.assertEqual(spots[0]["place"]["latitude"], 0.0)

    def test_geocode_workspace_persists_completed_videos_atomically_on_mid_run_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            locfile = ws / "locations.json"
            locfile.write_text(
                json.dumps(
                    {
                        "videos": [
                            {"videoId": "v1", "concept": "서울", "locations": [{"name": "을지면옥"}]},
                            {"videoId": "v2", "concept": "서울", "locations": [{"name": "우래옥"}]},
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            calls = []

            def fake_search(key, text, **_kwargs):
                calls.append(text)
                if len(calls) == 1:
                    return (
                        {
                            "displayName": "을지면옥",
                            "address": "대한민국 서울특별시 종로구",
                            "latitude": 37.57,
                            "longitude": 126.99,
                            "googleMapsId": "ChIJ_EULJI",
                            "googleMapsUri": "https://maps.google.com/?cid=1",
                        },
                        None,
                    )
                raise RuntimeError("simulated mid-run crash")

            with patch.object(geocode, "search", side_effect=fake_search):
                with self.assertRaisesRegex(RuntimeError, "simulated mid-run crash"):
                    geocode.run_workspace("key", str(ws))

            saved = json.loads(locfile.read_text(encoding="utf-8"))
            self.assertEqual(saved["videos"][0]["locations"][0].get("googleMapsId"), "ChIJ_EULJI")


if __name__ == "__main__":
    unittest.main()
