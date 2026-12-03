"""Client for the Sunrei admin YouTube collection API (stdlib only).

The collector and skills store playlists, videos, texts, and extraction runs
through ``/admin/youtube/*`` instead of local state files, so they can run on
any machine that reaches the API.

``SUNREI_API_URL`` selects the server (default: production). Shared HTTP,
token refresh, pagination, and resumable write reconciliation live in
``common.admin_api.AdminApiClient``.
"""

import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common.admin_api import (  # noqa: E402,F401
    AdminApiClient,
    CollectionApiError,
    json_string,
    marker_document,
    workflow_write_key,
)


class CollectionApi(AdminApiClient):
    # ===== Playlists =====

    def list_playlists(self):
        return self.request("GET", "/admin/youtube/playlists")["data"]

    def get_playlist(self, playlist_id):
        return self._optional(f"/admin/youtube/playlists/{playlist_id}")

    def upsert_playlist(self, playlist_id, body):
        return self.request("PUT", f"/admin/youtube/playlists/{playlist_id}", body)

    def sync_playlist_videos(self, playlist_id, videos, initial_status=None):
        body = {"videos": videos}
        if initial_status:
            body["initialStatus"] = initial_status
        return self.request("PUT", f"/admin/youtube/playlists/{playlist_id}/videos", body)

    # ===== Videos =====

    def get_video(self, video_id):
        return self.request("GET", f"/admin/youtube/videos/{video_id}")

    def list_videos(self, playlist_id=None, status=None):
        return self._paged("/admin/youtube/videos", {"playlistId": playlist_id, "status": status})

    def update_video(self, video_id, status=None, stage=None, error=None):
        body = {key: value for key, value in {"status": status, "stage": stage, "error": error}.items() if value is not None}
        return self.request("PATCH", f"/admin/youtube/videos/{video_id}", body)

    def create_text(self, video_id, kind, segments=None, language=None, full_text=None, payload=None, params=None):
        body = {
            "kind": kind,
            "language": language,
            "segments": segments or [],
            "fullText": full_text,
            "payload": json_string(payload),
            "params": json_string(params),
        }
        return self._resumable_create_text(
            lambda: self.get_video(video_id),
            "video",
            f"/admin/youtube/videos/{video_id}/texts",
            body,
            params,
        )

    def create_extraction_run(self, video_id, body):
        return self._resumable_create_extraction_run(
            lambda: self.get_video(video_id),
            "video",
            f"/admin/youtube/videos/{video_id}/extraction-runs",
            body,
            ignored_fields=("startedAt", "finishedAt"),
        )
