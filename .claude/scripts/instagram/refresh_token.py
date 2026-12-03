"""Log in with Facebook and save a long-lived Instagram access token.

Business Discovery calls use a Facebook user token. By default this opens the
Facebook login dialog in the browser, catches the authorization code on
localhost, and exchanges it for a token that lasts about 60 days. The token
replaces instagram-access-token in deploy/secrets/secrets.enc.yaml through
`sops set --value-stdin`, so no secret appears in arguments or output.

Meta accepts the localhost redirect only while the app is in development mode.
The login and the exchange need instagram-app-id and instagram-app-secret in the
secrets file (add them with `sops deploy/secrets/secrets.enc.yaml`). If the
browser login fails, --token-stdin exchanges a Graph API Explorer token instead.

Usage:
    python3 .claude/scripts/instagram/refresh_token.py                     # browser login
    pbpaste | python3 .claude/scripts/instagram/refresh_token.py --token-stdin
"""

import http.server
import json
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from common.admin_api import UA  # noqa: E402
from common.sops import SECRETS_FILE, sops_secret  # noqa: E402

GRAPH = "https://graph.facebook.com/v25.0"
DIALOG = "https://www.facebook.com/v25.0/dialog/oauth"
CALLBACK_PORT = 9877  # Google 로그인용 login.py가 9876을 쓴다.
REDIRECT_URI = f"http://localhost:{CALLBACK_PORT}/callback"
SCOPES = "instagram_basic,instagram_manage_insights,pages_show_list,pages_read_engagement"
LOGIN_TIMEOUT_SECONDS = 300
KST = timezone(timedelta(hours=9))


def save_token(token):
    result = subprocess.run(
        ["sops", "set", "--value-stdin", str(SECRETS_FILE), '["stringData"]["instagram-access-token"]'],
        input=json.dumps(token),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"sops set failed: {result.stderr.strip()[-300:]}")


def graph_token(params):
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(f"{GRAPH}/oauth/access_token?{query}", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # 요청 URL에 앱 시크릿과 토큰이 들어 있어서 Meta가 준 오류 내용만 보여 준다.
        payload = json.loads(error.read() or b"{}").get("error", {})
        raise SystemExit(f"Token request failed (HTTP {error.code}): #{payload.get('code')} {payload.get('message')}") from error


class CallbackHandler(http.server.BaseHTTPRequestHandler):
    result = None

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        CallbackHandler.result = {key: values[0] for key, values in urllib.parse.parse_qs(parsed.query).items()}
        message = "Login failed. You can close this tab." if "error" in self.result else "Logged in. You can close this tab."
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(f"<html><body><h2>{message}</h2></body></html>".encode())

    def log_message(self, format, *args):
        pass


def login_code(app_id):
    state = secrets.token_urlsafe(16)
    params = {"client_id": app_id, "redirect_uri": REDIRECT_URI, "state": state, "response_type": "code", "scope": SCOPES}
    server = http.server.HTTPServer(("localhost", CALLBACK_PORT), CallbackHandler)
    server.timeout = 1
    print("Opening the Facebook login in your browser. Opt in the Sunrei Page and the Instagram account.")
    webbrowser.open(f"{DIALOG}?{urllib.parse.urlencode(params)}")
    deadline = time.time() + LOGIN_TIMEOUT_SECONDS
    try:
        while CallbackHandler.result is None and time.time() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    result = CallbackHandler.result
    if result is None:
        raise SystemExit("Timed out waiting for the Facebook login")
    if "error" in result:
        raise SystemExit(f"Login failed: {result.get('error_reason') or result['error']} {result.get('error_description', '')}".strip())
    if result.get("state") != state or not result.get("code"):
        raise SystemExit("Login callback did not match this request; try again")
    return result["code"]


def main():
    app_id = sops_secret("instagram-app-id")
    app_secret = sops_secret("instagram-app-secret")
    if "--token-stdin" in sys.argv:
        token = sys.stdin.read().strip()
        if not token:
            raise SystemExit("No token on stdin")
    else:
        code = login_code(app_id)
        token = graph_token({"client_id": app_id, "client_secret": app_secret, "redirect_uri": REDIRECT_URI, "code": code})["access_token"]

    body = graph_token({
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": token,
    })
    save_token(body["access_token"])
    expires_in = body.get("expires_in")
    expiry = (f"expires around {datetime.now(KST) + timedelta(seconds=int(expires_in)):%Y-%m-%d %H:%M} KST"
              if expires_in else "no expiry returned")
    print(f"Saved a long-lived token to {SECRETS_FILE.name}; {expiry}. Commit the file to keep it.")


if __name__ == "__main__":
    main()
