"""Offline unit tests for source-agnostic Step 3 Sunrei creation (v2 schema)."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[2]
for extra in (SCRIPTS_DIR, SCRIPTS_DIR / "sunrei"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import create
from common.admin_api import CollectionApiError


class FakeSunreiClient:
    """In-memory fake of the Sunrei Admin API client boundary."""

    def __init__(self, *, sources=None, tags=None, sunreis=None, post_sunrei_error=None):
        self.sources = copy.deepcopy(sources or [])
        self.tags = copy.deepcopy(tags or [])
        self.sunreis = copy.deepcopy(sunreis or [])
        self.post_sunrei_error = post_sunrei_error
        self.calls: list[tuple[str, str, dict | None]] = []

    def list_sources(self, q=None):
        self.calls.append(("GET", "/admin/sources", {"q": q}))
        if not q:
            return list(self.sources)
        term = q.lower()
        return [
            s
            for s in self.sources
            if any(term in (s.get(f) or "").lower() for f in ("name", "nameKo", "nameEn"))
        ]

    def create_source(self, payload):
        self.calls.append(("POST", "/admin/sources", copy.deepcopy(payload)))
        created = {"id": f"SRC_{len(self.sources) + 1}", **payload}
        self.sources.append(created)
        return created

    def list_tags(self):
        self.calls.append(("GET", "/admin/tags", None))
        return list(self.tags)

    def create_tag(self, label_ko, label_en, description=None):
        payload = {"labelKo": label_ko, "labelEn": label_en}
        if description is not None:
            payload["description"] = description
        self.calls.append(("POST", "/admin/tags", payload))
        created = {"id": f"TAG_{len(self.tags) + 1}", "labelKo": label_ko, "labelEn": label_en}
        self.tags.append(created)
        return created

    def list_sunreis(self, source_id=None):
        self.calls.append(("GET", "/admin/sunreis", {"sourceId": source_id}))
        if not source_id:
            return list(self.sunreis)
        return [s for s in self.sunreis if s.get("sourceId") == source_id]

    def create_sunrei(self, payload):
        self.calls.append(("POST", "/admin/sunreis", copy.deepcopy(payload)))
        if self.post_sunrei_error is not None:
            raise self.post_sunrei_error
        created_spots = [{"id": f"SS_{i + 1}", **spot} for i, spot in enumerate(payload.get("spots", []))]
        created = {
            "id": f"SR_{len(self.sunreis) + 1}",
            "sourceId": payload["sourceId"],
            "title": payload["title"],
            "link": payload.get("link"),
            "publishedAt": "2026-12-08T00:00:00Z" if payload.get("published") else None,
            "spots": created_spots,
        }
        self.sunreis.append(created)
        return created


def sample_v2_sunrei_json() -> dict:
    return {
        "sourceId": None,
        "published": False,
        "title": "소시민 시리즈",
        "summary": "소시민 시리즈 성지순례 장소 모음 (기후현, 1곳)",
        "description": "줄거리",
        "link": "https://www.animepilgrimage.com/kr/anime/shoshimin",
        "images": [],
        "spots": [
            {
                "title": "이시구레 커피",
                "context": "소시민 시리즈 EP7 등장 장소",
                "sourceLink": None,
                "images": [],
                "tagIds": ["TAG_EXISTING_SPOT"],
                "place": {
                    "name": "이시구레 커피",
                    "address": "일본 기후현 기후시",
                    "latitude": 35.41881,
                    "longitude": 136.75917,
                    "googleMapsId": "ChIJ_1",
                    "category": "CAFE",
                },
            }
        ],
        "_source": {
            "type": "animepilgrimage",
            "slug": "shoshimin",
            "source": {
                "type": "ANIME",
                "name": "소시민 시리즈",
                "nameKo": "소시민 시리즈",
                "nameEn": "Shoshimin Series",
                "synopsis": "줄거리",
                "externalUrl": None,
            },
            "tagCandidates": [
                {"labelKo": "애니메이션", "labelEn": "Anime"},
                {"labelKo": "기후현", "labelEn": "Gifu"},
                "성지순례",
            ],
        },
    }


class SourceResolutionTest(unittest.TestCase):
    def test_resolve_source_reuses_same_type_and_ignores_other_types(self):
        client = FakeSunreiClient(
            sources=[
                {"id": "SRC_YT", "type": "YOUTUBE", "name": "소시민 시리즈", "externalUrl": None},
                {"id": "SRC_ANIME", "type": "ANIME", "name": "Shoshimin Series", "nameKo": "소시민 시리즈", "nameEn": "Shoshimin Series", "externalUrl": None},
            ]
        )
        sid, action = create.resolve_source(client, sample_v2_sunrei_json()["_source"]["source"], create_missing=False)
        self.assertEqual(sid, "SRC_ANIME")
        self.assertEqual(action, "reused")

    def test_resolve_source_dry_run_does_not_create(self):
        client = FakeSunreiClient(sources=[{"id": "SRC_YT", "type": "YOUTUBE", "name": "소시민 시리즈"}])
        sid, action = create.resolve_source(client, sample_v2_sunrei_json()["_source"]["source"], create_missing=False)
        self.assertIsNone(sid)
        self.assertEqual(action, "will_create")
        self.assertFalse(any(m == "POST" for m, _, _ in client.calls))


class TagResolutionTest(unittest.TestCase):
    def test_resolve_tags_matches_bilingual_labels_and_creates_missing_with_label_ko_and_en(self):
        client = FakeSunreiClient(
            tags=[
                {"id": "TAG_ANIME", "labelKo": "애니메이션", "labelEn": "Anime"},
                {"id": "TAG_GIFU", "labelKo": "기후", "labelEn": "Gifu"},
            ]
        )
        candidates = [
            {"labelKo": "애니메이션", "labelEn": "Anime"},
            {"labelKo": "기후현", "labelEn": "gifu"},
            "성지순례",
        ]

        tag_ids, matched, created, to_create = create.resolve_tags(client, candidates, create_missing=False)
        self.assertEqual(tag_ids, ["TAG_ANIME", "TAG_GIFU"])
        self.assertEqual([t["id"] for t in matched], ["TAG_ANIME", "TAG_GIFU"])
        self.assertEqual(created, [])
        self.assertEqual(to_create, [{"labelKo": "성지순례", "labelEn": "성지순례"}])
        self.assertFalse(any(m == "POST" for m, _, _ in client.calls))

        tag_ids, matched, created, to_create = create.resolve_tags(client, candidates, create_missing=True)
        self.assertEqual(tag_ids, ["TAG_ANIME", "TAG_GIFU", "TAG_3"])
        self.assertEqual(created, [{"id": "TAG_3", "labelKo": "성지순례", "labelEn": "성지순례"}])
        self.assertEqual(to_create, [])
        post_calls = [body for m, path, body in client.calls if m == "POST" and path == "/admin/tags"]
        self.assertEqual(post_calls, [{"labelKo": "성지순례", "labelEn": "성지순례"}])


class EndToEndCreateWorkflowTest(unittest.TestCase):
    def test_dry_run_is_non_mutating_and_attaches_matched_tags_to_spots(self):
        client = FakeSunreiClient(
            tags=[{"id": "TAG_ANIME", "labelKo": "애니메이션", "labelEn": "Anime"}],
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sunrei.json").write_text(json.dumps(sample_v2_sunrei_json(), ensure_ascii=False), encoding="utf-8")

            exit_code, output = create.run_create(ws, client=client, dry_run=True)

            self.assertEqual(exit_code, 0)
            self.assertFalse(any(m == "POST" for m, _, _ in client.calls))
            self.assertEqual(output["sourceAction"], "will_create")
            self.assertEqual(output["published"], False)
            self.assertEqual(output["willCreateTags"], [
                {"labelKo": "기후현", "labelEn": "Gifu"},
                {"labelKo": "성지순례", "labelEn": "성지순례"},
            ])
            payload = json.loads((ws / "payload.json").read_text(encoding="utf-8"))
            self.assertNotIn("tagIds", payload)
            self.assertEqual(payload["spots"][0]["tagIds"], ["TAG_EXISTING_SPOT", "TAG_ANIME"])

    def test_live_mode_creates_source_tags_and_draft_sunrei(self):
        client = FakeSunreiClient()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sunrei.json").write_text(json.dumps(sample_v2_sunrei_json(), ensure_ascii=False), encoding="utf-8")

            exit_code, result = create.run_create(ws, client=client, dry_run=False)

            self.assertEqual(exit_code, 0)
            self.assertEqual(result["sourceId"], "SRC_1")
            self.assertEqual(result["sourceAction"], "created")
            self.assertEqual(result["sunreiId"], "SR_1")
            self.assertIs(result["published"], False)
            self.assertEqual(result["spotCount"], 1)

            sunrei_post = next(body for m, path, body in client.calls if m == "POST" and path == "/admin/sunreis")
            self.assertEqual(sunrei_post["sourceId"], "SRC_1")
            self.assertIs(sunrei_post["published"], False)
            self.assertNotIn("tagIds", sunrei_post)
            self.assertEqual(sunrei_post["spots"][0]["tagIds"], ["TAG_EXISTING_SPOT", "TAG_1", "TAG_2", "TAG_3"])
            self.assertTrue((ws / "result.json").is_file())

    def test_live_mode_detects_existing_link_before_mutating_tags_or_posting(self):
        client = FakeSunreiClient(
            sources=[{"id": "SRC_1", "type": "ANIME", "name": "소시민 시리즈"}],
            sunreis=[
                {
                    "id": "SR_EXISTING",
                    "sourceId": "SRC_1",
                    "link": "https://www.animepilgrimage.com/kr/anime/shoshimin",
                }
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sunrei.json").write_text(json.dumps(sample_v2_sunrei_json(), ensure_ascii=False), encoding="utf-8")

            exit_code, result = create.run_create(ws, client=client, dry_run=False)

            self.assertEqual(exit_code, 2)
            self.assertEqual(result["status"], "conflict")
            self.assertEqual(result["existingId"], "SR_EXISTING")
            self.assertFalse(any(m == "POST" for m, _, _ in client.calls))

    def test_live_mode_handles_http_409_conflict_from_server(self):
        client = FakeSunreiClient(
            sources=[{"id": "SRC_1", "type": "ANIME", "name": "소시민 시리즈"}],
            post_sunrei_error=CollectionApiError("POST", "/admin/sunreis", 409, {"existingId": "SR_RACE"}),
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sunrei.json").write_text(json.dumps(sample_v2_sunrei_json(), ensure_ascii=False), encoding="utf-8")

            exit_code, result = create.run_create(ws, client=client, dry_run=False)

            self.assertEqual(exit_code, 2)
            self.assertEqual(result["status"], "conflict")
            self.assertEqual(result["existingId"], "SR_RACE")

    def test_rejects_legacy_v1_spot_fields(self):
        bad = sample_v2_sunrei_json()
        bad["spots"][0]["youtubeLink"] = "https://youtu.be/legacy"
        with self.assertRaises(ValueError):
            create.validate_and_finalize_payload(bad, source_id="SRC_1", spot_tag_ids=[], publish_override=False)

        bad_top = sample_v2_sunrei_json()
        bad_top["tagIds"] = ["TAG_1"]
        with self.assertRaises(ValueError):
            create.validate_and_finalize_payload(bad_top, source_id="SRC_1", spot_tag_ids=[], publish_override=False)

    def test_offline_dry_run_and_publish_override_and_assemble_roundtrip(self):
        sys.path.insert(0, str(SCRIPTS_DIR / "animepilgrimage"))
        import assemble_sunrei

        anime_info = {
            "anime": {
                "animeId": "A1",
                "animeSlug": "shoshimin",
                "title": {"kr": "소시민 시리즈", "en": "Shoshimin Series"},
                "synopsis": {"kr": "줄거리"},
                "studio": {"kr": ["라핀 트랙"], "en": ["Lapin Track"]},
            },
            "placeCount": 1,
            "places": [],
        }
        locations = {
            "slug": "shoshimin",
            "places": [
                {
                    "placeId": "p1",
                    "name": "이시구레 커피",
                    "ep": 7,
                    "type": "EP",
                    "cityId": "JP-gifu-gifu",
                    "latitude": 35.41881,
                    "longitude": 136.75917,
                    "address": "일본 기후현 기후시",
                    "googleMapsId": "ChIJ_1",
                }
            ],
        }
        assembled = assemble_sunrei.build_sunrei_json(anime_info, locations)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sunrei.json").write_text(json.dumps(assembled, ensure_ascii=False), encoding="utf-8")

            # Offline dry-run (client=None)
            code, summary = create.run_create(ws, client=None, dry_run=True, publish_override=True)
            self.assertEqual(code, 0)
            self.assertEqual(summary["sourceAction"], "will_create")
            self.assertIs(summary["published"], True)
            self.assertEqual(len(summary["willCreateTags"]), 3)

            # Live round-trip from assemble_sunrei output directly into create.run_create
            client = FakeSunreiClient()
            code, result = create.run_create(ws, client=client, dry_run=False, publish_override=True)
            self.assertEqual(code, 0)
            self.assertIs(result["published"], True)
            self.assertEqual(result["spotCount"], 1)
            self.assertEqual(len(result["createdTags"]), 3)

    def test_main_uses_sops_admin_token_not_login_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "sunrei.json").write_text(json.dumps(sample_v2_sunrei_json(), ensure_ascii=False), encoding="utf-8")
            with (
                mock.patch.object(create, "admin_token", return_value=None),
                mock.patch.object(sys, "argv", ["create.py", "--workspace", str(ws)]),
            ):
                code = create.main()
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
