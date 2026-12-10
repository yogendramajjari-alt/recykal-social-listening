"""
Instagram source adapter (Meta Graph API).

Catches media where the Recykal IG Business account is @-tagged. Requires:
  - IG Business/Creator account linked to the Recykal Facebook Page
  - a Meta app with instagram_basic + instagram_manage_comments (app review)
  - a long-lived access token

Endpoint: GET /{ig-user-id}/tags  (media the account is tagged in)
Docs: Instagram Platform > Mentions / Tags
"""
import time
import requests

from common import log
from store import get_meta, set_meta

LABEL = "Instagram"
GRAPH = "https://graph.facebook.com"


def is_enabled(cfg):
    ig = cfg.get("instagram", {})
    return bool(ig.get("enabled"))


def fetch(cfg):
    if cfg["poller"].get("mock_mode", True):
        from mock_data import sample_for
        return sample_for("instagram")

    ig = cfg["instagram"]
    token = ig.get("access_token")
    ig_id = ig.get("ig_user_id")
    ver = ig.get("api_version", "v21.0")
    if not token or not ig_id:
        log("Instagram enabled but ig_user_id/access_token missing — skipping.", "WARN")
        return []

    url = f"{GRAPH}/{ver}/{ig_id}/tags"
    params = {
        "fields": "id,caption,permalink,timestamp,username,media_type",
        "access_token": token,
        "limit": 25,
    }
    resp = requests.get(url, params=params, timeout=40)
    if resp.status_code != 200:
        raise RuntimeError(f"Instagram API {resp.status_code}: {resp.text[:300]}")

    own = (ig.get("own_username") or "recykaldotcom").lower()
    out = []
    for m in resp.json().get("data", []):
        # skip our own account's posts — own content is not a "mention"
        if (m.get("username") or "").lower() == own:
            continue
        out.append({
            "id": f"ig-{m.get('id')}",
            "source": "instagram",
            "action": "TAG",
            "actor_name": m.get("username", "Instagram user"),
            "actor_url": f"https://www.instagram.com/{m.get('username','')}/" if m.get("username") else "",
            "text": m.get("caption", ""),
            "permalink": m.get("permalink", ""),
            "occurred_at": m.get("timestamp", ""),
        })

    # comment mentions: scan comments on OUR OWN recent posts for the keyword.
    # Throttled (several API calls) to avoid rate limits.
    kws = [k.lower() for k in ig.get("keywords", ["Recykal"])]
    scan_interval = int(ig.get("comment_scan_interval", 1800))
    last = get_meta("ig_last_comment_scan")
    due = not (last and (time.time() - float(last)) < scan_interval) if last else True
    if due:
        try:
            base = f"{GRAPH}/{ver}"
            media = requests.get(f"{base}/{ig_id}/media",
                                 params={"fields": "id,permalink", "access_token": token,
                                         "limit": int(ig.get("comment_scan_posts", 15))},
                                 timeout=40).json()
            for m in media.get("data", []):
                cr = requests.get(f"{base}/{m['id']}/comments",
                                  params={"fields": "text,username,timestamp", "access_token": token,
                                          "limit": 50}, timeout=30).json()
                for c in cr.get("data", []):
                    txt = c.get("text", "") or ""
                    if not any(k in txt.lower() for k in kws):
                        continue
                    out.append({
                        "id": f"igc-{c.get('id')}",
                        "source": "instagram",
                        "action": "COMMENT_MENTION",
                        "actor_name": c.get("username", "Instagram user"),
                        "actor_url": f"https://www.instagram.com/{c.get('username','')}/" if c.get("username") else "",
                        "text": txt,
                        "permalink": m.get("permalink", ""),
                        "occurred_at": c.get("timestamp", ""),
                    })
            set_meta("ig_last_comment_scan", time.time())
        except Exception as e:  # noqa: BLE001
            log(f"Instagram comment scan failed: {e}", "WARN")
    return out
