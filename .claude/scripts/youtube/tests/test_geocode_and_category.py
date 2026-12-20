"""Unit tests for map-URL coordinate biasing and PlaceCategory propagation."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import create_sunrei  # noqa: E402
import export_reviewed_locations  # noqa: E402
import geocode  # noqa: E402
import location_workflow  # noqa: E402
from common.places import normalize_place_category  # noqa: E402


class MapUrlCoordsAndBiasTests(unittest.TestCase):
    def test_extract_maps_coords_prefers_exact_3d4d_over_viewport_at(self):
        url = (
            "https://www.google.com/maps/place/Viewpoint+Eilean+Donan+Castle/"
            "@57.2749,-5.5190,16z/data=!3m1!4b1!4m6!3m5!1s0x488e9b:0x1234!8m2!3d57.2738!4d-5.5162"
        )
        self.assertEqual(geocode.extract_maps_coords(url), (57.2738, -5.5162))

    def test_extract_maps_coords_falls_back_to_at_coords_and_rejects_invalid(self):
        self.assertEqual(
            geocode.extract_maps_coords("https://www.google.com/maps/@35.6629,139.6666,17z"),
            (35.6629, 139.6666),
        )
        self.assertIsNone(geocode.extract_maps_coords("https://www.google.com/maps/@99.0,139.6,17z"))
        self.assertIsNone(geocode.extract_maps_coords(""))

    def test_resolve_short_map_url_returns_cid_and_coords(self):
        final_url = (
            "https://www.google.com/maps/place/Test/@57.27,-5.51,15z/"
            "data=!4m6!3m5!1s0x488e9b:0x10!8m2!3d57.2738!4d-5.5162"
        )

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def geturl(self):
                return final_url

        with patch.object(geocode.urllib.request, "urlopen", return_value=FakeResponse()):
            resolved = geocode.resolve_short_map_url("https://maps.app.goo.gl/example")
        self.assertEqual(resolved["cid"], "16")
        self.assertEqual(resolved["coords"], (57.2738, -5.5162))

    def test_search_candidates_attaches_location_bias_circle(self):
        captured = {}

        def fake_http(method, url, headers=None, body=None):
            captured["body"] = body
            return 200, {
                "places": [
                    {
                        "id": "ChIJ_TEST",
                        "displayName": {"text": "Viewpoint Eilean Donan Castle"},
                        "formattedAddress": "Dornie, UK",
                        "location": {"latitude": 57.2738, "longitude": -5.5162},
                        "googleMapsUri": "https://maps.google.com/?cid=16",
                        "types": ["tourist_attraction"],
                        "businessStatus": "OPERATIONAL",
                    }
                ]
            }

        with patch.object(geocode, "http_json", side_effect=fake_http):
            cands, err = geocode.search_candidates(
                "key", "Viewpoint Eilean Donan Castle Scotland", location_bias=(57.2738, -5.5162)
            )
        self.assertIsNone(err)
        self.assertEqual(len(cands), 1)
        self.assertEqual(
            captured["body"]["locationBias"],
            {"circle": {"center": {"latitude": 57.2738, "longitude": -5.5162}, "radius": 500.0}},
        )


class PlaceCategoryPropagationTests(unittest.TestCase):
    def test_normalize_place_category_priority_and_mappings(self):
        self.assertEqual(normalize_place_category("SHOP", ["restaurant"]), "SHOP")
        self.assertEqual(normalize_place_category(None, ["japanese_izakaya_restaurant", "restaurant"]), "RESTAURANT")
        self.assertEqual(normalize_place_category(None, ["dessert_shop", "store"]), "SHOP")
        self.assertEqual(normalize_place_category(None, ["coffee_shop", "food"]), "CAFE")
        self.assertEqual(normalize_place_category(None, ["liquor_store", "bar"]), "SHOP")
        self.assertEqual(normalize_place_category("BAR", ["liquor_store", "bar"]), "BAR")
        self.assertEqual(normalize_place_category(None, ["bar", "restaurant"]), "BAR")
        self.assertEqual(normalize_place_category(None, ["hotel", "lodging"]), "STAY")
        self.assertEqual(normalize_place_category(None, ["tourist_attraction", "shopping_mall"]), "SIGHTSEEING")
        self.assertEqual(normalize_place_category(None, ["national_park"]), "PARK")
        self.assertEqual(normalize_place_category(None, ["train_station"]), "TRANSPORT")
        self.assertEqual(normalize_place_category("museum", []), "SIGHTSEEING")
        self.assertEqual(normalize_place_category("lodging", []), "STAY")
        self.assertIsNone(normalize_place_category("unknown_kind", []))

    def test_export_and_build_spots_forward_place_category(self):
        review = {
            "runId": "run-1",
            "videos": [{"videoId": "vid1", "title": "Tokyo Trip"}],
            "places": [
                {
                    "candidateId": "c1",
                    "videoId": "vid1",
                    "name": "Mandarake Shibuya",
                    "decision": "verified-pending-admin-review",
                    "sceneTimeSeconds": 100,
                    "sourceUrl": "https://www.youtube.com/watch?v=vid1&t=100",
                    "description": "Retro hobby shop.",
                    "lookupId": "ChIJ_1",
                    "sourceCandidateIds": ["c1"],
                    "serverRunId": None,
                    "place": {
                        "name": "Mandarake Shibuya",
                        "address": "Shibuya, Tokyo",
                        "latitude": 35.66,
                        "longitude": 139.69,
                        "googleMapsId": "ChIJ_1",
                        "category": "SHOP",
                    },
                },
                {
                    "candidateId": "c2",
                    "videoId": "vid1",
                    "name": "Mystery Venue",
                    "decision": "verified-pending-admin-review",
                    "sceneTimeSeconds": 200,
                    "sourceUrl": "https://www.youtube.com/watch?v=vid1&t=200",
                    "description": "Visited spot.",
                    "lookupId": "ChIJ_2",
                    "sourceCandidateIds": ["c2"],
                    "serverRunId": None,
                    "place": {
                        "name": "Mystery Venue",
                        "address": "Tokyo",
                        "latitude": 35.67,
                        "longitude": 139.70,
                        "googleMapsId": "ChIJ_2",
                    },
                },
            ],
        }
        exported = export_reviewed_locations.export_locations(review)
        locs = exported["videos"][0]["locations"]
        self.assertEqual(locs[0]["category"], "SHOP")
        self.assertNotIn("category", locs[1])

        spots, skipped = create_sunrei.build_spots(exported, ["TAG1"])
        self.assertEqual(skipped, 0)
        self.assertEqual(spots[0]["place"]["category"], "SHOP")
        self.assertNotIn("category", spots[1]["place"])

    def test_location_workflow_infers_category_from_provider_types(self):
        identity = {
            "candidateId": "c1",
            "status": "ready",
            "name": "Test Diner",
            "area": "Tokyo",
            "premises": "1-2-3",
        }
        provider = {
            "places": [
                {
                    "id": "ChIJ_DINER",
                    "displayName": {"text": "Test Diner"},
                    "formattedAddress": "1-2-3 Tokyo",
                    "location": {"latitude": 35.68, "longitude": 139.76},
                    "types": ["japanese_restaurant", "restaurant"],
                }
            ]
        }
        comparison = {
            "status": "accepted",
            "nameMatches": True,
            "areaMatches": True,
            "premisesMatches": True,
            "reason": "exact match",
        }
        with patch.object(location_workflow, "run_structured", return_value=comparison):
            res = location_workflow.match_identity(identity, "key", lookup=lambda _k, _q: provider)
        self.assertEqual(res["status"], "accepted")
        self.assertEqual(res["place"]["category"], "RESTAURANT")


if __name__ == "__main__":
    unittest.main()
