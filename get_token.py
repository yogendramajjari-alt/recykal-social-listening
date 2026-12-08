"""
One-shot LinkedIn OAuth helper.

Run this AFTER the Community Management API product is approved on your app and
you've put client_id / client_secret into config.json.

It:
  1. opens LinkedIn's consent screen in your browser,
  2. catches the redirect on http://localhost:8000/callback,
  3. exchanges the code for access_token + refresh_token,
  4. writes them into config.json.

Make sure http://localhost:8000/callback is listed as an Authorized redirect
URL on your app's Auth tab.

    python get_token.py
"""
import http.server
import socketserver
import threading
import time
import urllib.parse
import webbrowser

import requests

from common import load_config, save_config, log

REDIRECT_URI = "http://localhost:8000/callback"
PORT = 8000
# Scopes for reading organization notifications / social actions.
SCOPES = "r_organization_social rw_organization_admin openid profile"

_auth_code = {"code": None, "error": None}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        qs = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(qs)
        _auth_code["code"] = params.get("code", [None])[0]
        _auth_code["error"] = params.get("error_description", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        msg = ("Authorization received. You can close this tab and return to the terminal."
               if _auth_code["code"] else
               f"Authorization failed: {_auth_code['error']}")
        self.wfile.write(f"<html><body style='font-family:sans-serif;padding:40px'>"
                         f"<h3>{msg}</h3></body></html>".encode())

    def log_message(self, *args):  # silence default logging
        return


def _serve_once():
    with socketserver.TCPServer(("", PORT), _Handler) as httpd:
        while _auth_code["code"] is None and _auth_code["error"] is None:
            httpd.handle_request()


def main():
    cfg = load_config()
    li = cfg["linkedin"]
    if not li.get("client_id") or li["client_id"].startswith("PASTE"):
        log("Set linkedin.client_id and client_secret in config.json first.", "ERROR")
        return

    auth_url = (
        "https://www.linkedin.com/oauth/v2/authorization?"
        + urllib.parse.urlencode({
            "response_type": "code",
            "client_id": li["client_id"],
            "redirect_uri": REDIRECT_URI,
            "scope": SCOPES,
            "state": str(int(time.time())),
        })
    )

    t = threading.Thread(target=_serve_once, daemon=True)
    t.start()

    log("Opening LinkedIn consent screen in your browser...")
    log(f"If it doesn't open, paste this URL:\n{auth_url}")
    webbrowser.open(auth_url)

    # wait for the callback
    for _ in range(300):  # up to ~5 min
        if _auth_code["code"] or _auth_code["error"]:
            break
        time.sleep(1)

    if _auth_code["error"]:
        log(f"OAuth error: {_auth_code['error']}", "ERROR")
        return
    if not _auth_code["code"]:
        log("Timed out waiting for authorization.", "ERROR")
        return

    log("Exchanging code for tokens...")
    resp = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
        "grant_type": "authorization_code",
        "code": _auth_code["code"],
        "redirect_uri": REDIRECT_URI,
        "client_id": li["client_id"],
        "client_secret": li["client_secret"],
    }, timeout=30)

    if resp.status_code != 200:
        log(f"Token exchange failed {resp.status_code}: {resp.text[:400]}", "ERROR")
        return

    data = resp.json()
    li["access_token"] = data["access_token"]
    li["token_expires_at"] = int(time.time()) + int(data.get("expires_in", 5184000))
    if data.get("refresh_token"):
        li["refresh_token"] = data["refresh_token"]
    save_config(cfg)
    log("Success. Tokens written to config.json.")
    log("Now set poller.mock_mode=false and run: python poller.py")


if __name__ == "__main__":
    main()
