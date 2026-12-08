"""Offline unit tests for AnimePilgrimage fetch, geocode, and v2 sunrei.json assembly."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[2]
for extra in (SCRIPTS_DIR, SCRIPTS_DIR / "animepilgrimage"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import assemble_sunrei
import fetch_info
import reverse_geocode


def sample_anime_info() -> dict:
    return {
        "anime": {
            "animeId": "ANIME_1",
            "animeSlug": "shoshimin",
            "title": {
                "ja": "小市民シリーズ",
                "kr": "소시민 시리즈",
                "en": "Shoshimin Series",
            },
            "synopsis": {
                "kr": "기후시를 배경으로 두 고등학생이 소소한 미스터리를 풀어가는 이야기.",
                "en": "Two high schoolers solve everyday mysteries in Gifu.",
            },
            "studio": {
                "en": ["Lapin Track"],
                "kr": ["라핀 트랙"],
            },
        },
        "placeCount": 2,
        "places": [],
    }


def sample_locations() -> dict:
    return {
        "slug": "shoshimin",
        "places": [
            {
                "placeId": "p-1",
                "name": "이시구레 커피",
                "nameKr": "이시구레 커피",
                "nameEn": "Ishigure Coffee",
                "nameJa": "いしぐれ珈琲",
                "ep": 7,
                "type": "EP",
                "cityId": "JP-gifu-gifu",
                "latitude": 35.41881,
                "longitude": 136.75917,
                "address": "일본 〒500-8856 기후현 기후시",
                "googleMapsId": "ChIJ_test_1",
                "category": "CAFE",
            },
            {
                "placeId": "p-2",
                "name": "기후역",
                "nameKr": "기후역",
                "nameEn": "Gifu Station",
                "nameJa": "岐阜駅",
                "ep": None,
                "type": "OP",
                "cityId": "JP-gifu-gifu",
                "latitude": 35.4095,
                "longitude": 136.7565,
                "address": "일본 기후현 기후시",
                "googleMapsId": None,
            },
        ],
    }


class AssembleSunreiV2Test(unittest.TestCase):
    def test_build_sunrei_json_matches_v2_domain_schema(self):
        result = assemble_sunrei.build_sunrei_json(sample_anime_info(), sample_locations())

        self.assertIsNone(result["sourceId"])
        self.assertIs(result["published"], False)
        self.assertEqual(result["title"], "소시민 시리즈")
        self.assertTrue(result["summary"])
        self.assertIn("소시민 시리즈", result["summary"])
        self.assertEqual(
            result["description"],
            "기후시를 배경으로 두 고등학생이 소소한 미스터리를 풀어가는 이야기.",
        )
        self.assertEqual(result["link"], "https://www.animepilgrimage.com/kr/anime/shoshimin")
        self.assertEqual(result["images"], [])
        self.assertNotIn("tagIds", result)

        spots = result["spots"]
        self.assertEqual(len(spots), 2)

        first = spots[0]
        self.assertEqual(first["title"], "이시구레 커피")
        self.assertEqual(first["context"], "소시민 시리즈 EP7 등장 장소")
        self.assertIsNone(first["sourceLink"])
        self.assertEqual(first["tagIds"], [])
        self.assertEqual(first["images"], [])
        self.assertNotIn("description", first)
        self.assertNotIn("youtubeLink", first)
        self.assertEqual(first["place"]["category"], "CAFE")
        self.assertEqual(first["place"]["googleMapsId"], "ChIJ_test_1")

        second = spots[1]
        self.assertEqual(second["context"], "소시민 시리즈 등장 장소")
        self.assertEqual(second["place"]["category"], "OTHER")
        self.assertNotIn("googleMapsId", second["place"])

        source_meta = result["_source"]
        self.assertEqual(source_meta["type"], "animepilgrimage")
        self.assertEqual(source_meta["slug"], "shoshimin")
        self.assertNotIn("registryKey", source_meta)
        self.assertEqual(
            source_meta["source"],
            {
                "type": "ANIME",
                "name": "소시민 시리즈",
                "nameKo": "소시민 시리즈",
                "nameEn": "Shoshimin Series",
                "synopsis": "기후시를 배경으로 두 고등학생이 소소한 미스터리를 풀어가는 이야기.",
                "externalUrl": None,
            },
        )
        self.assertEqual(
            source_meta["tagCandidates"],
            [
                {"labelKo": "애니메이션", "labelEn": "Anime"},
                {"labelKo": "라핀 트랙", "labelEn": "Lapin Track"},
                {"labelKo": "기후현", "labelEn": "Gifu"},
            ],
        )

    def test_build_sunrei_json_skips_invalid_coordinates_and_rejects_unknown_category(self):
        locs = sample_locations()
        locs["places"].append(
            {
                "placeId": "p-bad-coord",
                "name": "Bad Coord",
                "latitude": 95.0,
                "longitude": 136.0,
                "address": "Somewhere",
            }
        )
        result = assemble_sunrei.build_sunrei_json(sample_anime_info(), locs)
        self.assertEqual(len(result["spots"]), 2)

        bad_cat = sample_locations()
        bad_cat["places"][0]["category"] = "INVALID_CATEGORY"
        with self.assertRaises(ValueError):
            assemble_sunrei.build_sunrei_json(sample_anime_info(), bad_cat)


class ReverseGeocodeTest(unittest.TestCase):
    def test_synthesize_address_uses_korean_prefecture_table(self):
        self.assertEqual(reverse_geocode.synthesize_address("JP-gifu-gifu"), "기후현 Gifu, 일본")
        self.assertEqual(reverse_geocode.synthesize_address("JP-tokyo-shibuya"), "도쿄도 Shibuya, 일본")
        self.assertEqual(reverse_geocode.synthesize_address(None), "")

    def test_reverse_geocode_passes_requested_language_via_stdlib_http(self):
        captured = {}

        def fake_http_json(method, url, headers=None, body=None, timeout=60):
            captured["method"] = method
            captured["url"] = url
            return 200, {
                "status": "OK",
                "results": [
                    {
                        "formatted_address": "Gifu, Japan",
                        "place_id": "ChIJ_gifu",
                    }
                ],
            }

        with mock.patch.object(reverse_geocode, "http_json", side_effect=fake_http_json):
            address, place_id = reverse_geocode.reverse_geocode(35.41881, 136.75917, "KEY123", language="en")

        self.assertEqual((address, place_id), ("Gifu, Japan", "ChIJ_gifu"))
        self.assertIn("language=en", captured["url"])
        self.assertIn("key=KEY123", captured["url"])


class FetchInfoCacheTest(unittest.TestCase):
    def test_load_slug_reads_fresh_cache_and_enriches_synopsis_from_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            by_anime_dir = tmp_dir / "by-anime"
            by_anime_dir.mkdir()
            master_file = tmp_dir / "master.json"
            (by_anime_dir / "shoshimin.json").write_text(
                json.dumps(
                    {
                        "anime": {"animeId": "A1", "animeSlug": "shoshimin", "title": {"kr": "소시민 시리즈"}},
                        "placeCount": 1,
                        "places": [{"placeId": "p1"}],
                    }
                ),
                encoding="utf-8",
            )
            master_file.write_text(
                json.dumps(
                    {
                        "anime": {
                            "A1": {
                                "anime": {
                                    "animeId": "A1",
                                    "animeSlug": "shoshimin",
                                    "synopsis": {"kr": "마스터 줄거리"},
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            with (
                mock.patch.object(fetch_info, "BY_ANIME_DIR", by_anime_dir),
                mock.patch.object(fetch_info, "MASTER_FILE", master_file),
            ):
                loaded = fetch_info.load_slug("shoshimin", max_age_days=90)

            self.assertEqual(loaded["anime"]["synopsis"], {"kr": "마스터 줄거리"})
            self.assertEqual(loaded["placeCount"], 1)


if __name__ == "__main__":
    unittest.main()
