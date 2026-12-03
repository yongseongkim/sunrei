"""Regression tests for Instagram collector idempotency and crash-recovery bugs."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

import download_reels
import extract_locations
import extraction_runs
import instagram_accounts
import instagram_collection_api
import location_tags
import reel_evidence
import renew_accounts


class InstagramEvidenceNullStartTests(unittest.TestCase):
    def test_non_timed_and_unmatched_quotes_preserve_null_start_seconds(self):
        evidence = {
            "audio": {"segments": [{"start": 0.0, "end": 2.0, "text": "오프닝 멘트"}, {"start": 3.2, "end": 4.8, "text": "필동전자방"}]},
            "onscreen": {"segments": [{"start": 4.0, "end": 5.0, "text": "전자방"}]},
        }
        items = extraction_runs.evidence_items(
            [
                {"source": "speech", "quote": "오프닝 멘트"},
                {"source": "speech", "quote": "필동전자방"},
                {"source": "onscreen", "quote": "전자방"},
                {"source": "caption", "quote": "성수 본점"},
                {"source": "speech", "quote": "없는 말"},
            ],
            evidence,
        )
        self.assertEqual([item["startSeconds"] for item in items], [0.0, 3.2, 4.0, None, None])


class InstagramCollectionApiResumeTests(unittest.TestCase):
    def test_resumable_create_text_and_run_reconcile_on_lost_response(self):
        api = instagram_collection_api.InstagramCollectionApi(
            base_url="https://example.invalid",
            token_provider=lambda: "eyJhbGciOiJIUzI1NiJ9.eyJleHAiOjk5OTk5OTk5OTl9.sig",
            resume_writes=True,
        )
        stored_texts = []
        stored_runs = []
        post_calls = {"texts": 0, "runs": 0}

        def fake_request(method, path, body=None, query=None, timeout=120):
            if method == "GET" and path == "/admin/instagram/posts/P1":
                return {"post": {"id": "P1"}, "texts": list(stored_texts), "runs": list(stored_runs)}
            if method == "POST" and path == "/admin/instagram/posts/P1/texts":
                post_calls["texts"] += 1
                stored_texts.append({"id": "IT1", **body})
                raise instagram_collection_api.CollectionApiError(method, path, 0, {"error": "timeout"})
            if method == "POST" and path == "/admin/instagram/posts/P1/extraction-runs":
                post_calls["runs"] += 1
                stored_runs.append({"id": "IR1", "status": "SUCCEEDED", **body})
                raise instagram_collection_api.CollectionApiError(method, path, 0, {"error": "timeout"})
            raise AssertionError(f"unexpected {method} {path}")

        with patch.object(api, "request", side_effect=fake_request):
            first_text = api.create_text("P1", "WHISPER", segments=[{"start": 0, "end": 1, "text": "안녕"}], params={"model": "small"})
            second_text = api.create_text("P1", "WHISPER", segments=[{"start": 0, "end": 1, "text": "안녕"}], params={"model": "small"})
            first_run = api.create_extraction_run("P1", {"status": "SUCCEEDED", "rawOutput": json.dumps({"postId": "P1"}), "places": []})
            second_run = api.create_extraction_run("P1", {"status": "SUCCEEDED", "rawOutput": json.dumps({"postId": "P1"}), "places": []})

        self.assertEqual(first_text["id"], "IT1")
        self.assertEqual(second_text["id"], "IT1")
        self.assertEqual(post_calls["texts"], 1)
        self.assertEqual(first_run["id"], "IR1")
        self.assertEqual(second_run["id"], "IR1")
        self.assertEqual(post_calls["runs"], 1)


class InstagramAccountsIdempotencyTests(unittest.TestCase):
    def test_find_or_create_sunrei_matches_external_url_when_name_differs_from_username(self):
        class FakeApi:
            def __init__(self):
                self.created_sources = []

            def request(self, method, path, body=None, query=None):
                if method == "GET" and path == "/admin/sources":
                    if (query or {}).get("q"):
                        return {"data": [], "nextToken": None}
                    return {
                        "data": [
                            {
                                "id": "SRC_EXISTING",
                                "type": "INSTAGRAM",
                                "name": "최자로드 공식",
                                "externalUrl": "https://www.instagram.com/choiza11/",
                            }
                        ],
                        "nextToken": None,
                    }
                if method == "POST" and path == "/admin/sources":
                    self.created_sources.append(body)
                    return {"id": "SRC_DUP", **body}
                if method == "GET" and path == "/admin/sunreis":
                    return {"data": [{"id": "SR_EXISTING"}], "nextToken": None}
                if method == "GET" and path == "/admin/sunreis/SR_EXISTING":
                    return {"id": "SR_EXISTING", "title": "최자로드", "spots": []}
                raise AssertionError(f"unexpected {method} {path} {query}")

            def _paged(self, path, query):
                return self.request("GET", path, query=query)["data"]

        api = FakeApi()
        sunrei_id, source = instagram_accounts.find_or_create_sunrei(
            api, {"username": "choiza11", "name": "최자로드 공식"}
        )
        self.assertEqual(source["id"], "SRC_EXISTING")
        self.assertEqual(sunrei_id, "SR_EXISTING")
        self.assertEqual(api.created_sources, [])

    def test_register_baseline_skip_stores_skipped_posts_before_marking_backfill_completed(self):
        events = []

        class FakeApi:
            def upsert_account(self, account_id, body):
                events.append(("upsert_account", bool(body.get("backfillCompleted"))))
                return {"id": account_id, "username": body["username"], "syncEnabled": body.get("syncEnabled", True)}

            def upsert_posts(self, account_id, posts, initial_status=None):
                events.append(("upsert_posts", initial_status, len(posts)))
                return [p["id"] for p in posts], []

        profile = {"id": "IG1", "username": "choiza11", "name": "최자"}
        items = [{"id": "P1", "permalink": "https://www.instagram.com/p/ABC/", "timestamp": "2026-01-01T00:00:00+0000", "media_type": "IMAGE"}]
        instagram_accounts.register_account(FakeApi(), profile, items, sunrei_id="SR1", baseline="skip", sync_enabled=True)

        self.assertEqual(
            events,
            [
                ("upsert_account", False),
                ("upsert_posts", "SKIPPED", 1),
                ("upsert_account", True),
            ],
        )


class ReelAndTagResumeTests(unittest.TestCase):
    def test_existing_file_rejects_zero_byte_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            (out_dir / "EMPTY1.mp4").write_bytes(b"")
            self.assertIsNone(download_reels.existing_file(out_dir, "EMPTY1"))
            (out_dir / "GOOD1.mp4").write_bytes(b"mp4-bytes")
            self.assertEqual(download_reels.existing_file(out_dir, "GOOD1"), "GOOD1.mp4")

    def test_reel_evidence_retries_transient_errors_and_param_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ABC.json"
            # Valid no-audio-track result is complete
            path.write_text(json.dumps({
                "shortcode": "ABC",
                "whisperModel": "small",
                "ocrInterval": 1.0,
                "audio": {"error": "no audio track"},
                "onscreen": {"segments": []},
            }))
            self.assertTrue(reel_evidence.is_complete_evidence(path, "small", 1.0))
            self.assertFalse(reel_evidence.is_complete_evidence(path, "medium", 1.0))
            # Transient error must NOT be treated as complete
            path.write_text(json.dumps({
                "shortcode": "ABC",
                "whisperModel": "small",
                "ocrInterval": 1.0,
                "audio": {"error": "RuntimeError: ffmpeg crashed"},
                "onscreen": {"segments": []},
            }))
            self.assertFalse(reel_evidence.is_complete_evidence(path, "small", 1.0))

    def test_extract_locations_reprocesses_when_input_or_prompt_hash_changes(self):
        post = {"postId": "P1", "caption": "신규 캡션"}
        old_hash = extract_locations.post_input_sha256({"postId": "P1", "caption": "옛 캡션"})
        cur_hash = extract_locations.post_input_sha256(post)
        cached_same = {"P1": {"postId": "P1", "inputSha256": cur_hash, "promptSha256": "p1"}}
        cached_stale_input = {"P1": {"postId": "P1", "inputSha256": old_hash, "promptSha256": "p1"}}
        cached_stale_prompt = {"P1": {"postId": "P1", "inputSha256": cur_hash, "promptSha256": "p0"}}

        self.assertEqual(extract_locations.pending_posts([post], cached_same, "p1"), [])
        self.assertEqual(extract_locations.pending_posts([post], cached_stale_input, "p1"), [post])
        self.assertEqual(extract_locations.pending_posts([post], cached_stale_prompt, "p1"), [post])

    def test_location_tags_flushes_trailing_misses_when_probe_still_loads(self):
        def fake_load(code):
            return {"location": {"pk": "1", "name": "성수", "lat": 37.5, "lng": 127.0}} if code == "GOOD" else None

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "tags.json"
            results, login_wall = location_tags.collect_tags(
                ["GOOD", "MISS1", "MISS2"], {}, out_path, fake_load, delay=0.0
            )
        self.assertFalse(login_wall)
        self.assertEqual(results["GOOD"]["location"]["name"], "성수")
        self.assertEqual(results["MISS1"], {"location": None, "miss": True})
        self.assertEqual(results["MISS2"], {"location": None, "miss": True})

    def test_renew_accounts_uses_deterministic_run_dir_and_defers_throttled_reels(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = renew_accounts.account_run_dir("choiza11", Path(tmp))
            self.assertEqual(run_dir, Path(tmp) / "choiza11" / "current")

            posts = [
                {"id": "P_PHOTO", "shortcode": "AAA", "mediaType": "IMAGE", "permalink": "https://www.instagram.com/p/AAA/", "postedAt": "2026-01-01T00:00:00Z", "caption": "사진"},
                {"id": "P_REEL_MISSING", "shortcode": "BBB", "mediaType": "VIDEO", "permalink": "https://www.instagram.com/reel/BBB/", "postedAt": "2026-01-01T00:00:00Z", "caption": "릴스"},
            ]
            updates = []
            extraction_inputs = []

            class FakeApi:
                def set_location_tag(self, post_id, tag):
                    pass

                def create_text(self, post_id, kind, **kwargs):
                    return {"id": f"T_{post_id}_{kind}"}

                def create_extraction_run(self, post_id, body):
                    return {"id": f"R_{post_id}", "places": []}

                def update_post(self, post_id, **fields):
                    updates.append((post_id, fields))

                def list_posts(self, **kwargs):
                    return []

            def fake_run_uv(args, timeout, allowed=(0,)):
                script = Path(next(a for a in args if str(a).endswith(".py"))).name
                if script == "extract_locations.py":
                    input_path = Path(args[-2])
                    output_path = Path(args[-1])
                    inp = json.loads(input_path.read_text())
                    extraction_inputs.extend(p["postId"] for p in inp["posts"])
                    output_path.write_text(json.dumps({
                        "posts": {
                            p["postId"]: {"postId": p["postId"], "promotion": "NONE", "places": []}
                            for p in inp["posts"]
                        },
                        "batches": [{"batchId": "b1", "postIds": [p["postId"] for p in inp["posts"]]}],
                    }))
                return 0

            run_dir.mkdir(parents=True, exist_ok=True)
            with (
                patch.object(renew_accounts, "run_uv", side_effect=fake_run_uv),
                patch.object(renew_accounts, "load_google_api_key", return_value="fake-key"),
            ):
                renew_accounts.process_posts(FakeApi(), {"id": "A1", "username": "choiza11", "name": "최자"}, posts, run_dir)

            # Throttled/missing-evidence reel must NOT be extracted from caption alone; must be marked FAILED
            self.assertEqual(extraction_inputs, ["P_PHOTO"])
            self.assertIn(("P_REEL_MISSING", {"status": "FAILED", "stage": "download", "error": "Reel evidence unavailable (throttled or failed download)"}), updates)
            self.assertIn(("P_PHOTO", {"status": "COMPLETED", "stage": "done"}), updates)


if __name__ == "__main__":
    unittest.main()
