"""
YouTube source adapter (YouTube Data API v3) — free within the 10,000 unit/day quota.

Finds public videos that mention Recykal (keyword search of title/description).
Optionally also scans comments on the Recykal channel's own videos.

Needs only an API key (no channel ownership for keyword search).
  search.list     -> videos matching the keyword (100 units/call)
  commentThreads  -> optional comment scan
"""
import time
import requests

from common import log
from store import get_meta, set_meta
from common import now_utc
from datetime import timedelta

LABEL = "YouTube"
API = "https://www.googleapis.com/youtube/v3"


def is_enabled(cfg):
    yt = cfg.get("youtube", {})
    return bool(yt.get("enabled"))


def fetch(cfg):
    if cfg["poller"].get("mock_mode", True):
        from mock_data import sample_for
        return sample_for("youtube")

    yt = cfg["youtube"]
    key = yt.get("api_key")
    if not key:
        log("YouTube enabled but api_key missing — skipping.", "WARN")
        return []

    # Each search.list costs 100 of the 10,000 free daily quota units, so only
    # search once per `search_interval_seconds` (default hourly) instead of every
    # poll — otherwise the day's quota is exhausted in ~an hour (HTTP 429).
    interval = int(yt.get("search_interval_seconds", 3600))
    last = get_meta("yt_last_search")
    if last:
        try:
            if time.time() - float(last) < interval:
                return []  # throttled; not time to search yet
        except (TypeError, ValueError):
            pass

    keywords = yt.get("keywords", ["Recykal"])
    lookback_days = int(yt.get("lookback_days", 3))
    published_after = (now_utc() - timedelta(days=lookback_days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    out = []
    for kw in keywords:
        params = {
            "part": "snippet",
            "q": kw,
            "type": "video",
            "order": "date",
            "maxResults": 25,
            "publishedAfter": published_after,
            "key": key,
        }
        resp = requests.get(f"{API}/search", params=params, timeout=40)
        if resp.status_code == 429:
            # daily quota exhausted — back off until the next interval and don't
            # raise (so the dashboard error banner clears); quota resets ~midnight PT
            set_meta("yt_last_search", time.time())
            log("YouTube search quota exceeded (429) — backing off.", "WARN")
            return []
        if resp.status_code != 200:
            raise RuntimeError(f"YouTube API {resp.status_code}: {resp.text[:300]}")
        own_channel = yt.get("channel_id")
        for item in resp.json().get("items", []):
            sn = item.get("snippet", {})
            vid = item.get("id", {}).get("videoId")
            if not vid:
                continue
            # skip our own channel's videos — own content is not a "mention"
            if own_channel and sn.get("channelId") == own_channel:
                continue
            title = sn.get("title", "")
            desc = sn.get("description", "")
            out.append({
                "id": f"yt-{vid}",
                "source": "youtube",
                "action": "VIDEO_MENTION",
                "actor_name": sn.get("channelTitle", "YouTube channel"),
                "actor_url": f"https://www.youtube.com/channel/{sn.get('channelId','')}" if sn.get("channelId") else "",
                "text": f"{title}\n\n{desc}".strip(),
                "permalink": f"https://www.youtube.com/watch?v={vid}",
                "occurred_at": sn.get("publishedAt", ""),
            })
    # comment mentions: scan comments on OUR OWN channel's videos for the keyword
    # (commentThreads.list = 1 unit, cheap). Only our channel's videos are searchable.
    ch = yt.get("channel_id")
    if ch:
        try:
            cr = requests.get(f"{API}/commentThreads", params={
                "part": "snippet", "allThreadsRelatedToChannelId": ch,
                "searchTerms": " ".join(keywords), "maxResults": 50,
                "order": "time", "key": key}, timeout=40)
            if cr.status_code == 200:
                for it in cr.json().get("items", []):
                    snip = it.get("snippet", {})
                    top = snip.get("topLevelComment", {})
                    cs = top.get("snippet", {})
                    txt = cs.get("textDisplay", "")
                    if not any(k.lower() in txt.lower() for k in keywords):
                        continue
                    vid = snip.get("videoId", "")
                    cid = top.get("id", "")
                    out.append({
                        "id": f"ytc-{cid}",
                        "source": "youtube",
                        "action": "COMMENT_MENTION",
                        "actor_name": cs.get("authorDisplayName", "YouTube user"),
                        "actor_url": cs.get("authorChannelUrl", ""),
                        "text": txt,
                        "permalink": f"https://www.youtube.com/watch?v={vid}&lc={cid}",
                        "occurred_at": cs.get("publishedAt", ""),
                    })
        except Exception as e:  # noqa: BLE001
            log(f"YouTube comment scan failed: {e}", "WARN")

    set_meta("yt_last_search", time.time())
    set_meta("last_poll_youtube", now_utc().isoformat())
    return out
