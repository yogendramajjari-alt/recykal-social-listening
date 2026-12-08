"""
X / Twitter source adapter — WIRED BUT OFF BY DEFAULT.

X removed free mention tracking. Turning this on requires EITHER:
  - the X API Basic tier (~$200/month) with a bearer token, OR
  - a paid scraper (e.g. Apify) per-use.

Left disabled by choice to keep the monitor zero-cost. When you're ready to pay,
set twitter.enabled=true, add a bearer_token, and this uses the v2 recent-search
endpoint. The code path is here so flipping it on needs no rebuild.
"""
import requests

from common import log
from store import get_meta, set_meta
from common import now_utc

LABEL = "X / Twitter"
API = "https://api.twitter.com/2"


def is_enabled(cfg):
    tw = cfg.get("twitter", {})
    return bool(tw.get("enabled"))


def fetch(cfg):
    if cfg["poller"].get("mock_mode", True):
        from mock_data import sample_for
        return sample_for("twitter")

    tw = cfg["twitter"]
    token = tw.get("bearer_token")
    if not token:
        log("X/Twitter enabled but no bearer_token (needs paid API tier) — skipping.", "WARN")
        return []

    keywords = tw.get("keywords", ["Recykal"])
    query = " OR ".join(keywords) + " -is:retweet"
    params = {
        "query": query,
        "max_results": 25,
        "tweet.fields": "created_at,author_id",
        "expansions": "author_id",
        "user.fields": "username,name",
    }
    resp = requests.get(f"{API}/tweets/search/recent", params=params, timeout=40,
                        headers={"Authorization": f"Bearer {token}"})
    if resp.status_code != 200:
        raise RuntimeError(f"X API {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    users = {u["id"]: u for u in data.get("includes", {}).get("users", [])}

    out = []
    for t in data.get("data", []):
        u = users.get(t.get("author_id"), {})
        uname = u.get("username", "")
        out.append({
            "id": f"tw-{t.get('id')}",
            "source": "twitter",
            "action": "TWEET_MENTION",
            "actor_name": u.get("name", uname or "X user"),
            "actor_url": f"https://x.com/{uname}" if uname else "",
            "text": t.get("text", ""),
            "permalink": f"https://x.com/{uname}/status/{t.get('id')}" if uname else "",
            "occurred_at": t.get("created_at", ""),
        })
    set_meta("last_poll_twitter", now_utc().isoformat())
    return out
