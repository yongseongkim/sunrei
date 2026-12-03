"""Secret, API key, and local admin JWT resolution shared by collectors."""

import base64
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT / ".claude" / ".env"
SECRETS_FILE = ROOT / "deploy" / "secrets" / "secrets.enc.yaml"
CONF = ROOT / "sunrei-server" / "src" / "main" / "resources" / "application-local.conf"

_SECRETS: dict[str, str] = {}


def load_google_api_key():
    for name in ("YOUTUBE_API_KEY", "GOOGLE_MAPS_API_KEY"):
        value = os.environ.get(name)
        if value:
            return value
    if not CONF.is_file():
        return None
    m = re.search(r'youtubeApiKey\s*=\s*"?([^"\s]+)"?', CONF.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def load_env():
    env = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            k, _, v = line.partition("=")
            if k:
                env[k.strip()] = v.strip().strip('"')
    return env


def sops_secret(name, required=True):
    """Decrypt one stringData value from the SOPS secrets file.

    Needs GCP credentials with decrypt permission on the homelab-secrets key.
    Values are cached per process and never printed. A missing or undecryptable
    value exits, or returns None when ``required`` is false.
    """
    if name not in _SECRETS:
        out = subprocess.run(
            ["sops", "-d", "--extract", f'["stringData"]["{name}"]', str(SECRETS_FILE)],
            capture_output=True,
            text=True,
        )
        if out.returncode != 0 or not out.stdout.strip():
            if not required:
                return None
            reason = (out.stderr.strip().splitlines() or ["empty value"])[-1]
            raise SystemExit(f"Could not decrypt {name} from {SECRETS_FILE.name}: {reason}")
        _SECRETS[name] = out.stdout.strip()
    return _SECRETS[name]


def jwt_is_usable(token, minimum_seconds=60):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        value = json.loads(base64.urlsafe_b64decode(payload))
        return int(value["exp"]) > int(time.time()) + minimum_seconds
    except (IndexError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return False


def admin_token():
    """Resolve an admin JWT: env var, then .claude/.env, then mint one locally.

    The login-less flow signs a short-lived admin JWT with auth-jwt-secret
    (see auth/mint_token.py), so no SUNREI_ADMIN_TOKEN needs to be pre-set.
    """
    tok = os.environ.get("SUNREI_ADMIN_TOKEN") or load_env().get("SUNREI_ADMIN_TOKEN")
    if tok and jwt_is_usable(tok):
        return tok
    mint = ROOT / ".claude" / "scripts" / "auth" / "mint_token.py"
    if mint.is_file():
        out = subprocess.run([sys.executable, str(mint)], capture_output=True, text=True)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip().splitlines()[0]
    return None
