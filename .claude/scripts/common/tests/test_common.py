"""Offline unit tests for shared collector primitives and admin JWT minting."""

import base64
import hashlib
import hmac
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[2]
for extra in (SCRIPTS_DIR, SCRIPTS_DIR / "auth", SCRIPTS_DIR / "instagram", SCRIPTS_DIR / "youtube"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import mint_token
from common.admin_api import AdminApiClient, CollectionApiError, workflow_write_key
from common.atomic_io import acquire_lock, read_json, write_json_atomic
from common.models import EvidenceItem, GeocodedPlace, GeocodeStatus, PostStatus, Promotion, ReviewStatus, VideoStatus
from common.places import branch_mismatch, extra_words, looks_like_non_name, looks_unnamed, venue_warning
from common.sops import jwt_is_usable
from instagram_collection_api import InstagramCollectionApi


class AtomicIoTest(unittest.TestCase):
    def test_write_and_read_json_atomic_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "state.json"
            self.assertEqual(read_json(target, default={"empty": True}), {"empty": True})
            payload = {"한글": "값", "items": [1, 2, 3]}
            write_json_atomic(target, payload)
            self.assertEqual(read_json(target), payload)
            self.assertEqual(list(target.parent.glob("*.tmp")), [])

    def test_acquire_lock_rejects_concurrent_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "collector.lock"
            with acquire_lock(lock_path):
                with self.assertRaises(RuntimeError):
                    with acquire_lock(lock_path):
                        pass


class MintTokenTest(unittest.TestCase):
    def test_mint_produces_valid_hs256_admin_jwt(self):
        secret = "unit-test-jwt-secret-key-32-bytes"
        token, expires_at = mint_token.mint(secret, 15, "U_TEST_ADMIN", "admin@sunrei.test")
        self.assertTrue(jwt_is_usable(token, minimum_seconds=60))

        header_b64, payload_b64, sig_b64 = token.split(".")
        expected_sig = mint_token.b64url(
            hmac.new(secret.encode(), f"{header_b64}.{payload_b64}".encode(), hashlib.sha256).digest()
        )
        self.assertEqual(sig_b64, expected_sig)

        def decode(part: str) -> dict:
            return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))

        header = decode(header_b64)
        payload = decode(payload_b64)
        self.assertEqual(header, {"alg": "HS256", "typ": "JWT"})
        self.assertEqual(payload["iss"], mint_token.ISSUER)
        self.assertEqual(payload["sub"], "U_TEST_ADMIN")
        self.assertEqual(payload["userId"], "U_TEST_ADMIN")
        self.assertEqual(payload["email"], "admin@sunrei.test")
        self.assertEqual(payload["role"], "admin")
        self.assertEqual(payload["exp"], expires_at)
        self.assertEqual(payload["exp"] - payload["iat"], 15 * 60)


class AdminApiClientTest(unittest.TestCase):
    def test_instagram_client_inherits_admin_api_not_youtube_methods(self):
        client = InstagramCollectionApi(base_url="https://api.example.invalid", token_provider=lambda: "tok")
        self.assertIsInstance(client, AdminApiClient)
        self.assertFalse(hasattr(client, "list_playlists"))
        self.assertFalse(hasattr(client, "get_video"))

    def test_token_provider_is_thread_safe_and_called_once(self):
        calls = 0
        minted, _ = mint_token.mint("secret", 30, "U1", "a@b.c")

        def provider():
            nonlocal calls
            calls += 1
            return minted

        client = AdminApiClient(base_url="https://api.example.invalid", token_provider=provider)
        results = []
        barrier = threading.Barrier(6)

        def worker():
            barrier.wait()
            results.append(client._token())

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(calls, 1)
        self.assertEqual(set(results), {minted})

    def test_optional_returns_none_only_for_404(self):
        client = AdminApiClient(base_url="https://api.example.invalid", token_provider=lambda: "tok")

        def raise_404(method, path, **kwargs):
            raise CollectionApiError(method, path, 404, {"error": "not found"})

        client.request = raise_404
        self.assertIsNone(client._optional("/admin/missing"))

        def raise_500(method, path, **kwargs):
            raise CollectionApiError(method, path, 500, {"error": "boom"})

        client.request = raise_500
        with self.assertRaises(CollectionApiError):
            client._optional("/admin/broken")

    def test_workflow_write_key_ignores_marker_and_json_whitespace(self):
        a = {"params": '{"model": "small", "workflowWriteKey": "old"}', "startedAt": "2026-01-01T00:00:00Z"}
        b = {"params": '{"model":"small"}', "startedAt": "2026-01-02T00:00:00Z"}
        self.assertEqual(
            workflow_write_key(a, "params", "workflowWriteKey", ("startedAt",)),
            workflow_write_key(b, "params", "workflowWriteKey", ("startedAt",)),
        )


class ModelsAndPlacesTest(unittest.TestCase):
    def test_models_serialize_to_api_shapes(self):
        self.assertEqual(str(VideoStatus.REVIEW_PENDING), "REVIEW_PENDING")
        self.assertEqual(str(PostStatus.SKIPPED), "SKIPPED")
        self.assertEqual(str(ReviewStatus.SUPERSEDED), "SUPERSEDED")
        self.assertEqual(str(Promotion.DISCLOSED_AD), "DISCLOSED_AD")
        self.assertEqual(str(GeocodeStatus.NOT_SEARCHED), "NOT_SEARCHED")

        ev = EvidenceItem(source="caption", quote="맛있다", start_seconds=None)
        self.assertEqual(ev.to_api_dict(), {"source": "caption", "quote": "맛있다", "startSeconds": None})

        place = GeocodedPlace(name="A" * 200, address="B" * 300, latitude=37.5, longitude=127.0, google_maps_id="gid")
        dto = place.to_api_dict()
        self.assertEqual(len(dto["name"]), 128)
        self.assertEqual(len(dto["address"]), 255)

    def test_place_guards_shared_behavior(self):
        self.assertTrue(looks_like_non_name("매일 11:00 - 22:00"))
        self.assertTrue(looks_unnamed("상호 미상 강남 식당"))
        self.assertEqual(extra_words("옛집", "옛집국수", "서울 홍대"), "국수")
        self.assertIsNone(extra_words("청춘극장", "청춘극장 행당직영점", "서울 성동구"))
        self.assertEqual(branch_mismatch("서울 종로구", "대한민국 서울특별시 용산구 1"), ["종로구"])
        self.assertIn("adds '국수'", venue_warning("옛집", "옛집국수", "서울 홍대", "대한민국 서울특별시 마포구 1"))


if __name__ == "__main__":
    unittest.main()
