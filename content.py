"""
Content Performance module — analytics on Recykal's OWN posts (distinct from the
mention monitor, which tracks what others say about us).

Tracks, refreshed every 24h:
  - what we posted + when, per platform
  - impressions, likes, comments, shares/reposts, saves
  - Instagram audience: location (city/country) + age breakdowns
  - LinkedIn impressions

Live data needs the Meta + LinkedIn apps live (tokens in config), plus the
instagram_manage_insights permission for IG insights. Until then (or when
config.poller.mock_mode is true) it uses sample data so the view renders.

CLI:
  python content.py           # refresh now
"""
import sqlite3
from contextlib import contextmanager

import requests

from common import DB_PATH, load_config, log, now_utc

PLATFORM = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id          TEXT PRIMARY KEY,     -- platform:post_id
    platform    TEXT,
    subtype     TEXT DEFAULT '',      -- for youtube: 'short' | 'long'
    text        TEXT,
    posted_at   TEXT,
    permalink   TEXT,
    impressions INTEGER DEFAULT 0,
    reach       INTEGER DEFAULT 0,
    likes       INTEGER DEFAULT 0,
    comments    INTEGER DEFAULT 0,
    shares      INTEGER DEFAULT 0,    -- shares / reposts
    saves       INTEGER DEFAULT 0,
    updated_at  TEXT
);
CREATE TABLE IF NOT EXISTS post_metrics_history (
    post_id     TEXT, date TEXT,
    impressions INTEGER, likes INTEGER, comments INTEGER, shares INTEGER,
    PRIMARY KEY (post_id, date)
);
CREATE TABLE IF NOT EXISTS audience (
    platform  TEXT, dimension TEXT, bucket TEXT, value REAL, captured_at TEXT,
    PRIMARY KEY (platform, dimension, bucket)
);
CREATE TABLE IF NOT EXISTS daily_stats (
    date TEXT, platform TEXT, followers INTEGER, posts INTEGER,
    impressions INTEGER, likes INTEGER, comments INTEGER, shares INTEGER,
    PRIMARY KEY (date, platform)
);
"""


@contextmanager
def _conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_content_db():
    with _conn() as con:
        con.executescript(SCHEMA)
        cols = [r[1] for r in con.execute("PRAGMA table_info(posts)").fetchall()]
        if "subtype" not in cols:
            con.execute("ALTER TABLE posts ADD COLUMN subtype TEXT DEFAULT ''")


# ---- storage ----------------------------------------------------------------
def upsert_post(p):
    today = now_utc().strftime("%Y-%m-%d")
    with _conn() as con:
        con.execute("""INSERT INTO posts
            (id,platform,subtype,text,posted_at,permalink,impressions,reach,likes,comments,shares,saves,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
              impressions=excluded.impressions, reach=excluded.reach, likes=excluded.likes,
              comments=excluded.comments, shares=excluded.shares, saves=excluded.saves,
              subtype=excluded.subtype, text=excluded.text, permalink=excluded.permalink,
              updated_at=excluded.updated_at""",
            (p["id"], p["platform"], p.get("subtype", ""), p.get("text", ""), p.get("posted_at", ""),
             p.get("permalink", ""), p.get("impressions", 0), p.get("reach", 0),
             p.get("likes", 0), p.get("comments", 0), p.get("shares", 0),
             p.get("saves", 0), now_utc().isoformat()))
        con.execute("""INSERT OR REPLACE INTO post_metrics_history
            (post_id,date,impressions,likes,comments,shares) VALUES (?,?,?,?,?,?)""",
            (p["id"], today, p.get("impressions", 0), p.get("likes", 0),
             p.get("comments", 0), p.get("shares", 0)))


def set_audience(platform, dimension, buckets):
    """buckets: dict {label: value}."""
    with _conn() as con:
        con.execute("DELETE FROM audience WHERE platform=? AND dimension=?", (platform, dimension))
        for label, val in buckets.items():
            con.execute("INSERT OR REPLACE INTO audience VALUES (?,?,?,?,?)",
                        (platform, dimension, label, val, now_utc().isoformat()))


def get_posts(limit=100, platform=None):
    with _conn() as con:
        if platform:
            rows = con.execute("SELECT * FROM posts WHERE platform=? ORDER BY posted_at DESC LIMIT ?",
                               (platform, limit)).fetchall()
        else:
            rows = con.execute("SELECT * FROM posts ORDER BY posted_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_audience(platform, dimension):
    with _conn() as con:
        rows = con.execute(
            "SELECT bucket, value FROM audience WHERE platform=? AND dimension=? ORDER BY value DESC",
            (platform, dimension)).fetchall()
        return [(r["bucket"], r["value"]) for r in rows]


def posts_by_month(platform=None, months=18):
    """Monthly posting volume + engagement from the real post history."""
    with _conn() as con:
        if platform:
            rows = con.execute(
                "SELECT substr(posted_at,1,7) m, COUNT(*) posts, "
                "SUM(likes+comments+shares) eng, SUM(impressions) imp "
                "FROM posts WHERE posted_at!='' AND platform=? GROUP BY m ORDER BY m",
                (platform,)).fetchall()
        else:
            rows = con.execute(
                "SELECT substr(posted_at,1,7) m, COUNT(*) posts, "
                "SUM(likes+comments+shares) eng, SUM(impressions) imp "
                "FROM posts WHERE posted_at!='' GROUP BY m ORDER BY m").fetchall()
    out = [{"month": r["m"], "posts": r["posts"], "eng": r["eng"] or 0,
            "imp": r["imp"] or 0} for r in rows if r["m"]]
    return out[-months:]


def top_posts(limit=6, platform=None):
    """Best-performing posts by engagement (likes+comments+shares)."""
    with _conn() as con:
        q = ("SELECT * FROM posts WHERE posted_at!='' "
             + ("AND platform=? " if platform else "")
             + "ORDER BY (likes+comments+shares) DESC, impressions DESC LIMIT ?")
        args = ((platform, limit) if platform else (limit,))
        return [dict(r) for r in con.execute(q, args).fetchall()]


def snapshot_daily():
    """Record today's followers + aggregate metrics per platform for trend charts."""
    from common import now_utc
    today = now_utc().strftime("%Y-%m-%d")
    with _conn() as con:
        for plat in ("linkedin", "instagram", "facebook", "youtube"):
            s = channel_stats(plat) if plat != "youtube" else None
            if plat == "youtube":
                yt = youtube_channel_stats()
                foll, posts = yt["subs"], yt["video_count"]
                row = con.execute("SELECT SUM(impressions) i, SUM(likes) l, SUM(comments) c, "
                                  "SUM(shares) sh FROM posts WHERE platform='youtube'").fetchone()
                imp, lk, cm, shv = row["i"] or 0, row["l"] or 0, row["c"] or 0, row["sh"] or 0
            else:
                foll, posts = s["followers"], s["posts"]
                imp, lk, cm, shv = s["impressions"], s["likes"], s["comments"], s["shares"]
            con.execute("INSERT OR REPLACE INTO daily_stats VALUES (?,?,?,?,?,?,?,?)",
                        (today, plat, foll, posts, imp, lk, cm, shv))


def follower_series(days=60):
    """{platform: [(date, followers), ...]} for trend charts."""
    with _conn() as con:
        rows = con.execute(
            "SELECT date, platform, followers FROM daily_stats ORDER BY date").fetchall()
    out = {}
    for r in rows:
        out.setdefault(r["platform"], []).append((r["date"], r["followers"]))
    return out


def content_summary():
    with _conn() as con:
        rows = con.execute(
            "SELECT platform, COUNT(*) posts, SUM(impressions) imp, SUM(likes) likes, "
            "SUM(comments) comments, SUM(shares) shares FROM posts GROUP BY platform").fetchall()
        return {r["platform"]: dict(r) for r in rows}


# ---- live fetchers (best-effort; gated by tokens / mock_mode) ----------------
def _fetch_instagram(cfg):
    ig = cfg.get("instagram", {})
    token, uid, ver = ig.get("access_token"), ig.get("ig_user_id"), ig.get("api_version", "v21.0")
    if not token or not uid:
        return [], {}
    base = f"https://graph.facebook.com/{ver}"
    max_posts = int(ig.get("max_posts", 2000))
    insights_limit = int(ig.get("insights_limit", 150))

    # 1) paginate ALL media — like_count + comments_count come in the list itself
    #    (cheap), so every post gets real likes/comments without a per-post call.
    media_items = []
    url = f"{base}/{uid}/media"
    params = {"fields": "id,caption,permalink,timestamp,media_type,like_count,comments_count",
              "access_token": token, "limit": 100}
    while url and len(media_items) < max_posts:
        j = requests.get(url, params=params, timeout=45).json()
        media_items.extend(j.get("data", []))
        url = j.get("paging", {}).get("next")   # a full URL incl. params
        params = None
    media_items = media_items[:max_posts]

    posts = []
    for m in media_items:
        posts.append({"id": f"instagram:{m['id']}", "platform": "instagram",
                      "text": m.get("caption", ""), "posted_at": m.get("timestamp", ""),
                      "permalink": m.get("permalink", ""),
                      "likes": m.get("like_count", 0) or 0, "comments": m.get("comments_count", 0) or 0,
                      "impressions": 0, "reach": 0, "shares": 0, "saves": 0})

    # 2) reach / saves / shares via per-post insights for the most recent N only
    #    (Meta rate-limits bulk historical insights). Older posts keep likes+comments.
    def _insights(mid):
        for metrics in ("reach,saved,views,shares", "reach,saved"):
            jj = requests.get(f"{base}/{mid}/insights",
                              params={"metric": metrics, "access_token": token}, timeout=20).json()
            if jj.get("data"):
                return {i["name"]: i.get("values", [{}])[0].get("value", 0) for i in jj["data"]}
        return {}
    for m, p in list(zip(media_items, posts))[:insights_limit]:
        try:
            v = _insights(m["id"])
            p["reach"] = v.get("reach", 0)
            p["impressions"] = v.get("views", v.get("reach", 0))
            p["saves"] = v.get("saved", 0)
            p["shares"] = v.get("shares", 0)
        except Exception:  # noqa: BLE001
            pass
    # audience: age + city (follower_demographics) — API returns raw follower
    # counts per bucket; convert to % of followers (and keep top cities only).
    def _pct(counts, top=None):
        total = sum(counts.values()) or 1
        items = sorted(counts.items(), key=lambda x: -x[1])
        if top:
            items = items[:top]
        return {k: round(v / total * 100, 1) for k, v in items}

    audience = {}
    for dim, top in (("age", None), ("city", 8)):
        try:
            dem = requests.get(f"{base}/{uid}/insights",
                               params={"metric": "follower_demographics", "period": "lifetime",
                                       "timeframe": "this_month", "breakdown": dim,
                                       "metric_type": "total_value", "access_token": token},
                               timeout=30).json()
            tv = dem.get("data", [{}])[0].get("total_value", {}).get("breakdowns", [{}])[0].get("results", [])
            counts = {r["dimension_values"][0]: r["value"] for r in tv}
            audience[dim] = _pct(counts, top=top)
        except Exception as e:  # noqa: BLE001
            log(f"IG {dim} demographics failed: {e}", "WARN")
    return posts, audience


def _fetch_ig_followers(cfg):
    ig = cfg["instagram"]
    base = f"https://graph.facebook.com/{ig.get('api_version','v21.0')}"
    r = requests.get(f"{base}/{ig['ig_user_id']}",
                     params={"fields": "followers_count", "access_token": ig["access_token"]},
                     timeout=30)
    if r.status_code == 200:
        set_channel_followers("instagram", r.json().get("followers_count", 0))


def _fetch_facebook(cfg):
    """LIVE: Recykal's own Facebook Page — followers + all posts with likes/comments/
    shares (from the feed, cheap) and impressions/reach via per-post insights for the
    most recent N. Mirrors the Instagram fetcher."""
    fb = cfg.get("facebook", {})
    token, pid, ver = fb.get("page_access_token"), fb.get("page_id"), fb.get("api_version", "v21.0")
    if not token or not pid:
        return []
    base = f"https://graph.facebook.com/{ver}"
    try:
        acc = requests.get(f"{base}/{pid}",
                           params={"fields": "followers_count,fan_count", "access_token": token},
                           timeout=30).json()
        set_channel_followers("facebook", acc.get("followers_count") or acc.get("fan_count") or 0)
    except Exception as e:  # noqa: BLE001
        log(f"FB followers fetch failed: {e}", "WARN")

    max_posts = int(fb.get("max_posts", 3000))
    insights_limit = int(fb.get("insights_limit", 100))

    # like_count/comment_count need pages_read_user_content (advanced access). With
    # the current token we can still map every post's content, link and shares.
    rich = bool(fb.get("advanced_access"))   # flip on once the upgraded token is in
    fields = ("message,permalink_url,created_time,shares"
              + (",likes.summary(true),comments.summary(true),reactions.summary(true)" if rich else ""))
    items = []
    url = f"{base}/{pid}/posts"
    params = {"fields": fields, "access_token": token, "limit": 100}
    while url and len(items) < max_posts:
        j = requests.get(url, params=params, timeout=45).json()
        if "error" in j:
            log(f"FB posts page error: {j['error'].get('message','')[:140]}", "WARN")
            break
        items.extend(j.get("data", []))
        url = j.get("paging", {}).get("next")
        params = None
    items = items[:max_posts]

    posts = []
    for m in items:
        likes = ((m.get("reactions", {}) or m.get("likes", {}) or {}).get("summary", {}) or {}).get("total_count", 0)
        comments = ((m.get("comments", {}) or {}).get("summary", {}) or {}).get("total_count", 0)
        posts.append({"id": f"facebook:{m['id']}", "platform": "facebook",
                      "text": m.get("message", ""), "posted_at": m.get("created_time", ""),
                      "permalink": m.get("permalink_url", ""),
                      "likes": likes, "comments": comments,
                      "shares": ((m.get("shares", {}) or {}).get("count", 0)),
                      "impressions": 0, "reach": 0, "saves": 0})

    # impressions/reach need read_insights (advanced); only attempt when enabled
    if rich:
        for m, p in list(zip(items, posts))[:insights_limit]:
            try:
                ins = requests.get(f"{base}/{m['id']}/insights",
                                   params={"metric": "post_impressions,post_impressions_unique",
                                           "access_token": token}, timeout=20).json()
                vals = {i["name"]: i.get("values", [{}])[0].get("value", 0) for i in ins.get("data", [])}
                p["impressions"] = vals.get("post_impressions", 0)
                p["reach"] = vals.get("post_impressions_unique", 0)
            except Exception:  # noqa: BLE001
                pass
    log(f"Facebook LIVE: {len(posts)} posts refreshed ({'full metrics' if rich else 'content+links+shares; likes/comments need advanced access'}).")
    return posts


def _fetch_linkedin(cfg):
    """LinkedIn org share statistics (impressions + engagement) via Community Mgmt API."""
    li = cfg.get("linkedin", {})
    if not li.get("access_token"):
        return []
    # Implemented when the LinkedIn app is live: GET /rest/organizationalEntityShareStatistics
    # and /rest/posts?author={org} for post text/time. Left as a stub returning [] until then.
    log("LinkedIn content stats: app not live yet — skipping.", "INFO")
    return []


def _iso_seconds(dur):
    import re
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", dur or "")
    if not m:
        return 0
    h, mn, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mn * 60 + s


def fetch_youtube_channel(cfg):
    """LIVE: Recykal's own YouTube channel — subs, video/short counts, and per-video
    views/likes/comments. Shares are NOT in the public Data API (owner-only Analytics
    API), so shares stay 0 here. Shorts classified by duration <= 60s (heuristic)."""
    from store import set_meta
    yt = cfg.get("youtube", {})
    key, ch = yt.get("api_key"), yt.get("channel_id")
    if not key or not ch:
        return
    base = "https://www.googleapis.com/youtube/v3"
    c = requests.get(f"{base}/channels",
                     params={"part": "snippet,statistics,contentDetails", "id": ch, "key": key},
                     timeout=30).json()
    if not c.get("items"):
        log("YouTube channel not found.", "WARN")
        return
    item = c["items"][0]
    st = item["statistics"]
    set_meta("yt_subs", st.get("subscriberCount", 0))
    set_meta("yt_video_count", st.get("videoCount", 0))
    set_meta("yt_view_count", st.get("viewCount", 0))
    set_meta("yt_channel_title", item["snippet"]["title"])
    set_meta("yt_channel_url", f"https://www.youtube.com/channel/{ch}")

    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    vids, token = [], None
    while len(vids) < 200:
        p = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50, "key": key}
        if token:
            p["pageToken"] = token
        pl = requests.get(f"{base}/playlistItems", params=p, timeout=30).json()
        vids += [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
        token = pl.get("nextPageToken")
        if not token:
            break

    shorts = longs = 0
    tot_likes = tot_comments = 0
    for i in range(0, len(vids), 50):
        batch = vids[i:i + 50]
        v = requests.get(f"{base}/videos",
                         params={"part": "snippet,statistics,contentDetails",
                                 "id": ",".join(batch), "key": key}, timeout=30).json()
        for it in v.get("items", []):
            sec = _iso_seconds(it["contentDetails"]["duration"])
            is_short = 0 < sec <= 60
            shorts += 1 if is_short else 0
            longs += 0 if is_short else 1
            sn, stt = it["snippet"], it["statistics"]
            tot_likes += int(stt.get("likeCount", 0) or 0)
            tot_comments += int(stt.get("commentCount", 0) or 0)
            upsert_post({"id": f"youtube:{it['id']}", "platform": "youtube",
                         "subtype": "short" if is_short else "long",
                         "text": sn["title"], "posted_at": sn["publishedAt"],
                         "permalink": f"https://www.youtube.com/watch?v={it['id']}",
                         "impressions": int(stt.get("viewCount", 0) or 0),
                         "likes": int(stt.get("likeCount", 0) or 0),
                         "comments": int(stt.get("commentCount", 0) or 0), "shares": 0})
    set_meta("yt_shorts_count", shorts)
    set_meta("yt_longs_count", longs)
    set_meta("yt_total_likes", tot_likes)
    set_meta("yt_total_comments", tot_comments)
    log(f"YouTube channel refreshed: {len(vids)} videos ({shorts} shorts, {longs} long).")


def set_channel_followers(platform, n):
    from store import set_meta
    set_meta(f"{platform}_followers", n)


def channel_stats(platform):
    """Follower count + aggregate post metrics for one platform's detail page."""
    from store import get_meta
    posts = get_posts(5000, platform=platform)
    try:
        followers = int(get_meta(f"{platform}_followers", 0) or 0)
    except (TypeError, ValueError):
        followers = 0
    return {
        "followers": followers,
        "posts": len(posts),
        "impressions": sum(p["impressions"] for p in posts),
        "likes": sum(p["likes"] for p in posts),
        "comments": sum(p["comments"] for p in posts),
        "shares": sum(p["shares"] for p in posts),
        "saves": sum(p.get("saves", 0) for p in posts),
    }


def youtube_channel_stats():
    from store import get_meta
    def _i(k):
        try:
            return int(get_meta(k, 0) or 0)
        except (TypeError, ValueError):
            return 0
    return {
        "title": get_meta("yt_channel_title", "Recykal"),
        "url": get_meta("yt_channel_url", ""),
        "subs": _i("yt_subs"),
        "video_count": _i("yt_video_count"),
        "view_count": _i("yt_view_count"),
        "shorts": _i("yt_shorts_count"),
        "longs": _i("yt_longs_count"),
        "likes": _i("yt_total_likes"),
        "comments": _i("yt_total_comments"),
    }


# ---- refresh ----------------------------------------------------------------
def refresh_all(cfg):
    init_content_db()

    # YouTube own-channel is LIVE whenever a key + channel_id exist (public stats).
    yt = cfg.get("youtube", {})
    if yt.get("api_key") and yt.get("channel_id"):
        try:
            fetch_youtube_channel(cfg)
        except Exception as e:  # noqa: BLE001
            log(f"YouTube channel refresh failed: {e}", "ERROR")

    # Each of Instagram / Facebook / LinkedIn goes LIVE independently once it has a
    # token; otherwise it shows sample data. (YouTube handled above.)
    from collections import defaultdict
    from content_mock import mock_posts, mock_audience, channel_followers
    mock_by = defaultdict(list)
    for p in mock_posts():
        mock_by[p["platform"]].append(p)
    folls = channel_followers()
    mock_mode = cfg["poller"].get("mock_mode", True)

    def _clear_mock(prefix):
        with _conn() as con:
            con.execute("DELETE FROM posts WHERE id LIKE ?", (prefix,))

    # --- Instagram ---
    if not mock_mode and cfg.get("instagram", {}).get("access_token"):
        try:
            _clear_mock("instagram:ig%")   # drop the sample rows
            ig_posts, ig_aud = _fetch_instagram(cfg)
            for p in ig_posts:
                upsert_post(p)
            for dim, buckets in ig_aud.items():
                if buckets:
                    set_audience("instagram", dim, buckets)
            _fetch_ig_followers(cfg)
            log(f"Instagram LIVE: {len(ig_posts)} posts refreshed.")
        except Exception as e:  # noqa: BLE001
            log(f"Instagram content refresh failed: {e}", "ERROR")
    else:
        for p in mock_by["instagram"]:
            upsert_post(p)
        for (plat, dim), b in mock_audience().items():
            if plat == "instagram":
                set_audience(plat, dim, b)
        set_channel_followers("instagram", folls["instagram"])

    # --- Facebook --- (_fetch_facebook also sets the real follower count).
    # No fake sample posts: show real followers only until real posts are available.
    if not mock_mode and cfg.get("facebook", {}).get("page_access_token"):
        try:
            fb_posts = _fetch_facebook(cfg)
            if fb_posts:
                _clear_mock("facebook:fb%")
                for p in fb_posts:
                    upsert_post(p)
        except Exception as e:  # noqa: BLE001
            log(f"Facebook content refresh failed: {e}", "ERROR")
    else:
        set_channel_followers("facebook", folls["facebook"])

    # --- LinkedIn --- (no fake sample posts; real followers only until live)
    if not mock_mode and cfg.get("linkedin", {}).get("access_token"):
        try:
            for p in _fetch_linkedin(cfg):
                upsert_post(p)
        except Exception as e:  # noqa: BLE001
            log(f"LinkedIn content refresh failed: {e}", "ERROR")
    elif mock_mode:
        set_channel_followers("linkedin", folls["linkedin"])
    else:
        # LIVE but not connected (no token) — show nothing, never the mock number
        set_channel_followers("linkedin", 0)


def maybe_refresh_scheduled(cfg):
    """Called from the poller loop: refresh content once every 24h."""
    from store import get_meta, set_meta
    today = now_utc().strftime("%Y-%m-%d")
    if get_meta("last_content_refresh") != today:
        log("Daily content refresh (24h).")
        refresh_all(cfg)
        set_meta("last_content_refresh", today)


if __name__ == "__main__":
    refresh_all(load_config())
