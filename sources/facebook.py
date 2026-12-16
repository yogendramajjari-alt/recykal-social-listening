"""
Facebook source adapter (Meta Graph API) — same Meta app as Instagram.

Catches posts where the Recykal Facebook Page is tagged. Requires:
  - admin of the Recykal Facebook Page (you are, via the Meta business)
  - pages_read_user_content + a Page access token (app review)

Endpoint: GET /{page-id}/tagged
Docs: Pages API > Tagged
"""
import requests

from common import log

LABEL = "Facebook"
GRAPH = "https://graph.facebook.com"


def is_enabled(cfg):
    fb = cfg.get("facebook", {})
    return bool(fb.get("enabled"))


def fetch(cfg):
    if cfg["poller"].get("mock_mode", True):
        from mock_data import sample_for
        return sample_for("facebook")

    fb = cfg["facebook"]
    token = fb.get("page_access_token")
    page_id = fb.get("page_id")
    ver = fb.get("api_version", "v21.0")
    if not token or not page_id:
        log("Facebook enabled but page_id/page_access_token missing — skipping.", "WARN")
        return []

    url = f"{GRAPH}/{ver}/{page_id}/tagged"
    params = {
        "fields": "message,permalink_url,from,created_time",
        "access_token": token,
        "limit": 25,
    }
    resp = requests.get(url, params=params, timeout=40)
    # /tagged needs pages_read_user_content (advanced access). Until App Review
    # grants it, Graph returns 400/401(code 190)/403 — skip quietly instead of
    # showing a red error on the dashboard. Everything else is a real failure.
    if resp.status_code in (400, 401, 403):
        log("Facebook mentions (/tagged) need pages_read_user_content — skipping until approved.", "WARN")
        return []
    if resp.status_code != 200:
        raise RuntimeError(f"Facebook API {resp.status_code}: {resp.text[:300]}")

    out = []
    for p in resp.json().get("data", []):
        frm = p.get("from", {}) or {}
        out.append({
            "id": f"fb-{p.get('id')}",
            "source": "facebook",
            "action": "TAG",
            "actor_name": frm.get("name", "Facebook user"),
            "actor_url": f"https://www.facebook.com/{frm.get('id','')}" if frm.get("id") else "",
            "text": p.get("message", ""),
            "permalink": p.get("permalink_url", ""),
            "occurred_at": p.get("created_time", ""),
        })
    return out
