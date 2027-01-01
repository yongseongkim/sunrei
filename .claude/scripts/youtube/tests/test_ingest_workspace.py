import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ingest_workspace as iw  # noqa: E402


class IngestWorkspaceTests(unittest.TestCase):
    def test_parse_video_id_accepts_urls_and_raw_ids(self):
        self.assertEqual(iw.parse_video_id("2CniUukT1As"), "2CniUukT1As")
        self.assertEqual(
            iw.parse_video_id("https://www.youtube.com/watch?v=2CniUukT1As&t=30"),
            "2CniUukT1As",
        )
        self.assertEqual(
            iw.parse_video_id("https://youtu.be/XXQ_aMRvupM?si=Y0AsSMMcLSbDqTUg"),
            "XXQ_aMRvupM",
        )
        self.assertEqual(
            iw.parse_video_id("https://www.youtube.com/shorts/qWfhPsNI9W8"),
            "qWfhPsNI9W8",
        )
        with self.assertRaises(ValueError):
            iw.parse_video_id("not-a-valid-id")

    def test_pick_ocr_languages_matches_region(self):
        self.assertEqual(
            iw.pick_ocr_languages({"title": "도쿄 카페 투어", "description": ""}),
            ["ko-KR", "ja-JP", "en-US"],
        )
        self.assertEqual(
            iw.pick_ocr_languages({"title": "대만 타이베이 커피", "description": ""}),
            ["ko-KR", "zh-Hant", "en-US"],
        )
        self.assertEqual(
            iw.pick_ocr_languages({"title": "상하이 카페", "description": ""}),
            ["ko-KR", "zh-Hans", "en-US"],
        )
        self.assertEqual(
            iw.pick_ocr_languages({"title": "강남 카페 투어", "description": ""}),
            ["ko-KR", "en-US"],
        )

    def test_download_media_720p_falls_back_to_mweb_on_bot_challenge(self):
        with mock.patch.object(iw.shutil, "which", return_value=None):
            self.assertIn("yt-dlp[default]", iw._yt_dlp_base())

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "vid_bot"
            run_dir.mkdir()
            calls = []

            def fake_which(binary):
                return {"yt-dlp": "/usr/local/bin/yt-dlp", "deno": None, "node": "/usr/local/bin/node"}.get(binary)

            def fake_run(command, **kwargs):
                calls.append(command)
                if len(calls) == 1:
                    return iw.subprocess.CompletedProcess(
                        command,
                        1,
                        stdout="",
                        stderr="ERROR: Sign in to confirm you're not a bot",
                    )
                media = run_dir / "source" / "vid_bot.mp4"
                media.write_bytes(b"mweb-format-18")
                return iw.subprocess.CompletedProcess(command, 0, stdout=f"{media}\n", stderr="")

            with mock.patch.object(iw.shutil, "which", side_effect=fake_which), \
                 mock.patch.object(iw.subprocess, "run", side_effect=fake_run):
                path = iw._download_media_720p(run_dir, "https://www.youtube.com/watch?v=vid_bot", video_only=True)

            self.assertTrue(path.is_file())
            self.assertEqual(len(calls), 2)
            self.assertIn("youtube:player_client=mweb", calls[1])
            self.assertIn("node", calls[1])
            # mweb format 18 is combined audio+video, so fallback must not force bestvideo-only
            self.assertNotIn("-f", calls[1])

    def test_shared_playlist_plan_build_stamp_match_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pl1 = root / "PL1"
            pl2 = root / "PL2"
            pl1.mkdir()
            pl2.mkdir()

            (pl1 / "video_info.json").write_text(
                json.dumps({
                    "type": "playlist",
                    "id": "PL1",
                    "title": "Playlist One",
                    "url": "https://www.youtube.com/playlist?list=PL1",
                    "channel": {"id": "UC1", "title": "Ch"},
                    "selectedVideos": [
                        {"videoId": "VID_SHARED1", "title": "Shared Video", "position": 0},
                        {"videoId": "VID_ONLY111", "title": "Only One", "position": 1},
                    ],
                }),
                encoding="utf-8",
            )
            (pl2 / "video_info.json").write_text(
                json.dumps({
                    "type": "playlist",
                    "id": "PL2",
                    "title": "Playlist Two",
                    "url": "https://www.youtube.com/playlist?list=PL2",
                    "channel": {"id": "UC1", "title": "Ch"},
                    "selectedVideos": [
                        {"videoId": "VID_SHARED1", "title": "Shared Video", "position": 0},
                    ],
                }),
                encoding="utf-8",
            )

            plan = iw.load_workspace_plan([str(pl1), str(pl2)])
            self.assertEqual(plan["ordered_vids"], ["VID_SHARED1", "VID_ONLY111"])
            self.assertEqual(len(plan["playlists_by_vid"]["VID_SHARED1"]), 2)
            self.assertEqual(plan["primary_ws"]["VID_SHARED1"], "PL1")

            # Seed run files for VID_SHARED1
            rdir = iw.run_dir_for(plan, "VID_SHARED1")
            rdir.mkdir(parents=True, exist_ok=True)
            iw.ensure_shared_symlinks(plan, "VID_SHARED1", "runs")
            self.assertTrue((pl2 / "runs" / "VID_SHARED1").is_symlink())

            (rdir / "metadata.json").write_text(
                json.dumps({
                    "videoId": "VID_SHARED1",
                    "title": "Shared Video",
                    "url": "https://www.youtube.com/watch?v=VID_SHARED1",
                    "description": "desc",
                    "durationSeconds": 120,
                    "playlists": plan["playlists_by_vid"]["VID_SHARED1"],
                }),
                encoding="utf-8",
            )
            (rdir / "evidence_timeline.json").write_text(
                json.dumps({
                    "durationSeconds": 120,
                    "sources": {"whisper": {"status": "ready"}},
                    "events": [
                        {"source": "whisper", "startSeconds": 10.0, "endSeconds": 15.0, "text": "코피 마메야에 왔습니다"},
                    ],
                }),
                encoding="utf-8",
            )
            (rdir / "creator_comments.json").write_text(
                json.dumps({"status": "complete", "comments": [], "coverage": {"complete": True}}),
                encoding="utf-8",
            )

            status, kept = iw.build_evidence_one(plan, "VID_SHARED1", "test-run")
            self.assertEqual(status, "complete")
            self.assertEqual(kept, 1)
            self.assertTrue((pl2 / "review" / "VID_SHARED1").is_symlink())

            # Phase 3 output + stamp-ids idempotency
            rev_dir = iw.review_dir_for(plan, "VID_SHARED1")
            (rev_dir / "02-candidates.json").write_text(
                json.dumps({
                    "schemaVersion": 1,
                    "runId": "test-run",
                    "contentId": "VID_SHARED1",
                    "stage": "candidates",
                    "status": "complete",
                    "records": [
                        {"observedName": "코피 마메야", "sceneStartSeconds": 10},
                        {"observedName": "코피 마메야", "sceneStartSeconds": 10},
                    ],
                    "excludedMentions": [],
                }),
                encoding="utf-8",
            )
            args = mock.MagicMock(
                workspaces=[str(pl1), str(pl2)],
                videos="VID_SHARED1",
                run_id="test-run",
                destination_focus=None,
            )
            iw.cmd_stamp_ids(args)
            stamped = json.loads((rev_dir / "02-candidates.json").read_text(encoding="utf-8"))
            cid1 = stamped["records"][0]["candidateId"]
            cid2 = stamped["records"][1]["candidateId"]
            self.assertNotEqual(cid1, cid2)

            # Re-stamping preserves identical candidate IDs
            iw.cmd_stamp_ids(args)
            restamped = json.loads((rev_dir / "02-candidates.json").read_text(encoding="utf-8"))
            self.assertEqual(restamped["records"][0]["candidateId"], cid1)
            self.assertEqual(restamped["records"][1]["candidateId"], cid2)

            # Phase 4 -> Phase 5 match-places: only ready entries queried, cached on revision
            (rev_dir / "03-identities.json").write_text(
                json.dumps({
                    "schemaVersion": 1,
                    "runId": "test-run",
                    "contentId": "VID_SHARED1",
                    "stage": "identity",
                    "status": "complete",
                    "records": [
                        {
                            "candidateId": cid1,
                            "decision": "ready",
                            "category": "CAFE",
                            "resolvedName": "코피 마메야",
                            "nativeName": "KOFFEE MAMEYA",
                            "aliases": ["KOFFEE MAMEYA"],
                            "premises": {"area": "도쿄 시부야"},
                            "lookupTarget": {"name": "코피 마메야", "nativeName": "KOFFEE MAMEYA", "area": "도쿄 시부야", "query": "KOFFEE MAMEYA Tokyo"},
                            "identityRevision": "rev-1",
                        },
                        {
                            "candidateId": cid2,
                            "decision": "held",
                            "identityRevision": "rev-2",
                        },
                    ],
                }),
                encoding="utf-8",
            )
            calls = []

            def fake_search(key, text, page_size=5, location_bias=None, bias_radius=500.0):
                calls.append(text)
                return ([{
                    "displayName": "KOFFEE MAMEYA",
                    "address": "4-15-3 Jingumae, Shibuya City, Tokyo",
                    "latitude": 35.668,
                    "longitude": 139.710,
                    "googleMapsId": "ChIJ_test_1",
                    "googleMapsUri": "https://maps.google.com/?cid=12345",
                    "types": ["cafe"],
                    "businessStatus": "OPERATIONAL",
                }], None)

            st, acc, held, skip = iw.match_places_one(rev_dir, "VID_SHARED1", "fake-key", searcher=fake_search, sleep_sec=0)
            self.assertEqual((st, acc, held, skip), ("complete", 1, 0, 1))
            self.assertEqual(len(calls), 1)
            # Second call with same identityRevision uses cache without calling searcher
            st2, acc2, held2, skip2 = iw.match_places_one(rev_dir, "VID_SHARED1", "fake-key", searcher=fake_search, sleep_sec=0)
            self.assertEqual((st2, acc2, held2, skip2), ("complete", 1, 0, 1))
            self.assertEqual(len(calls), 1)

            # Phase 6 -> export-locations: validates style and demotes missing coords
            (rev_dir / "05-review.json").write_text(
                json.dumps({
                    "schemaVersion": 1,
                    "runId": "test-run",
                    "contentId": "VID_SHARED1",
                    "stage": "final_review",
                    "status": "complete",
                    "concept": "도쿄 카페 투어",
                    "missedVenues": [],
                    "records": [
                        {
                            "candidateId": cid1,
                            "decision": "verified",
                            "identityRevision": "rev-1",
                            "publicName": "코피 마메야",
                            "category": "CAFE",
                            "isClosed": False,
                            "googleDisplayName": "KOFFEE MAMEYA",
                            "googleMapsId": "ChIJ_test_1",
                            "verifiedAddress": "4-15-3 Jingumae, Shibuya, Tokyo",
                            "latitude": 35.668,
                            "longitude": 139.710,
                            "sceneStartSeconds": 10,
                            "publicContext": "오모테산도 골목에 위치한 카페다.",
                        },
                        {
                            "candidateId": cid2,
                            "decision": "verified",
                            "identityRevision": "rev-2",
                            "publicName": "좌표 누락 매장",
                            "category": "CAFE",
                            "googleMapsId": None,
                            "latitude": None,
                            "longitude": None,
                            "publicContext": "좌표가 없다.",
                        },
                    ],
                }),
                encoding="utf-8",
            )
            doc, issues = iw.export_workspace_locations(plan, "PL2")
            self.assertEqual(doc["stats"]["verifiedLocations"], 1)
            self.assertEqual(doc["stats"]["heldCandidates"], 1)
            self.assertEqual(len(doc["videos"][0]["playlists"]), 2)
            self.assertEqual(len(issues), 1)
            self.assertIn("위치한", issues[0])

    def test_sync_closures_dry_run_and_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "PL1"
            ws.mkdir()
            (ws / "video_info.json").write_text(
                json.dumps({"type": "playlist", "id": "PL1", "title": "P", "selectedVideos": []}),
                encoding="utf-8",
            )
            (ws / "locations.json").write_text(
                json.dumps({"closedPlaces": [{"name": "Closed Cafe", "googleMapsId": "ChIJ_closed"}]}),
                encoding="utf-8",
            )
            patched = []

            class FakeClient:
                def __init__(self, base_url=None):
                    self.closed = False

                def request(self, method, path, body=None, query=None, timeout=120):
                    if method == "GET" and path == "/admin/sunreis/SR1":
                        return {
                            "id": "SR1",
                            "title": "P",
                            "publishedAt": None,
                            "images": [],
                            "spots": [{"place": {"id": "P1", "name": "Closed Cafe", "googleMapsId": "ChIJ_closed", "isClosed": self.closed}}],
                        }
                    if method == "PATCH" and path == "/admin/places/P1":
                        patched.append(body)
                        self.closed = bool(body.get("isClosed"))
                        return {"id": "P1", "name": "Closed Cafe", "isClosed": self.closed}
                    raise AssertionError(f"Unexpected {method} {path}")

            with mock.patch.object(iw, "AdminApiClient", FakeClient):
                iw.cmd_sync_closures(mock.MagicMock(workspaces=[str(ws)], sunreis="SR1", local=False, commit=False))
                self.assertEqual(patched, [])
                iw.cmd_sync_closures(mock.MagicMock(workspaces=[str(ws)], sunreis="SR1", local=False, commit=True))
                self.assertEqual(patched, [{"isClosed": True}])


if __name__ == "__main__":
    unittest.main()
