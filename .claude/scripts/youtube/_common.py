"""Shared helpers for the YouTube→Sunrei scripts (stdlib only, no external deps).

Common I/O, secret resolution, and HTTP helpers live in ``common/`` so YouTube
and Instagram collectors share one implementation without cross-importing.
"""

import sys
import urllib.request  # noqa: F401 — kept for tests patching _common.urllib.request
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common.admin_api import (  # noqa: E402,F401
    LOCAL_SERVER,
    PROD_SERVER,
    UA,
    admin_api,
    http_json,
    server_url,
)
from common.atomic_io import acquire_lock, read_json, write_json_atomic  # noqa: E402,F401
from common.sops import (  # noqa: E402,F401
    CONF,
    ENV_FILE,
    ROOT,
    SECRETS_FILE,
    admin_token,
    jwt_is_usable,
    load_env,
    load_google_api_key,
    sops_secret,
)

WS_ROOT = ROOT / ".claude" / "workspace" / "youtube"


def video_metadata(value):
    """Map a shared analyzer's YouTube .info.json to the public fields used by Sunrei."""
    if value.get("type") == "video" or value.get("videoId"):
        return value
    if (value.get("extractor_key") == "Youtube" and value.get("_type", "video") == "video"
            and value.get("id") and "entries" not in value):
        return {
            "videoId": value["id"],
            "title": value.get("title", ""),
            "description": value.get("description", ""),
            "channelId": value.get("channel_id", ""),
            "channelName": value.get("channel", ""),
            "url": value.get("webpage_url") or f"https://www.youtube.com/watch?v={value['id']}",
            "chapters": value.get("chapters") or [],
        }
    return value


def workspace(id_or_path):
    p = Path(id_or_path)
    return p if p.is_dir() else WS_ROOT / id_or_path
