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

    # hashtag mentions: public posts using #recykal etc. (works with a basic token,
    # no app review). ig_hashtag_search -> hashtag id, then {id}/recent_media.
    hscan_interval = int(ig.get("hashtag_scan_interval", 3600))
    hlast = get_meta("ig_last_hashtag_scan")
    hdue = not (hlast and (time.time() - float(hlast)) < hscan_interval) if hlast else True
    if hdue:
        tags = ig.get("hashtags") or [k.lstrip("#") for k in ig.get("keywords", ["Recykal"])]
        try:
            base = f"{GRAPH}/{ver}"
            # own-post permalinks, so our own #recykal posts don't count as mentions
            own_links = set()
            try:
                md = requests.get(f"{base}/{ig_id}/media",
                                  params={"fields": "permalink", "access_token": token, "limit": 50},
                                  timeout=30).json()
                own_links = {x.get("permalink") for x in md.get("data", []) if x.get("permalink")}
            except Exception:  # noqa: BLE001
                pass
            for tag in tags:
                q = tag.lstrip("#")
                hs = requests.get(f"{base}/ig_hashtag_search",
                                  params={"user_id": ig_id, "q": q, "access_token": token},
                                  timeout=30).json()
                hid = (hs.get("data") or [{}])[0].get("id")
                if not hid:
                    continue
                rm = requests.get(f"{base}/{hid}/recent_media",
                                  params={"user_id": ig_id,
                                          "fields": "id,caption,permalink,timestamp,media_type",
                                          "access_token": token,
                                          "limit": int(ig.get("hashtag_limit", 25))},
                                  timeout=40).json()
                for m in rm.get("data", []):
                    if m.get("permalink") in own_links:
                        continue  # our own post
                    out.append({
                        "id": f"igh-{m.get('id')}",
                        "source": "instagram",
                        "action": "HASHTAG_MENTION",
                        "actor_name": f"Instagram · #{q}",
                        "actor_url": m.get("permalink", ""),
                        "text": m.get("caption", ""),
                        "permalink": m.get("permalink", ""),
                        "occurred_at": m.get("timestamp", ""),
                    })
            set_meta("ig_last_hashtag_scan", time.time())
        except Exception as e:  # noqa: BLE001
            log(f"Instagram hashtag scan failed: {e}", "WARN")
    return out
