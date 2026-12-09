"""
Build a STATIC public snapshot of the Social Listening dashboard for GitHub Pages.

Runs in a fresh GitHub Actions runner (no prior DB needed):
  1. fetch live follower numbers (Instagram / YouTube / Facebook) + recent mentions
  2. compute totals + sentiment
  3. append today's follower counts to docs/history.json (a small, committed trend)
  4. write docs/index.html (self-contained, branded) + docs/data.json

The page is READ-ONLY: it shows the live numbers + mention feed. The interactive
case tools (AI draft, assign/accept, response bank) stay on the server/laptop app.

Run locally:  python build_static.py
In CI:        the workflow sets the API keys as env vars; common._overlay_env picks
              them up, so no secrets ever live in the repo.
"""
import html
import json
import os
from datetime import datetime, timezone

from common import load_config, log

DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
HISTORY = os.path.join(DOCS, "history.json")
MAX_FEED = 60          # mentions shown on the page
ENRICH_CAP = 50        # how many to run AI sentiment on per build (cost guard)

PLAT = {
    "instagram": {"label": "Instagram", "emoji": "📸"},
    "youtube":   {"label": "YouTube",   "emoji": "▶️"},
    "facebook":  {"label": "Facebook",  "emoji": "📘"},
    "linkedin":  {"label": "LinkedIn",  "emoji": "💼"},
    "x":         {"label": "X",          "emoji": "✖️"},
}


def _collect():
    """Populate a fresh temp DB with live numbers + recent mentions, return a data dict."""
    import store
    import content
    import poller
    from summarizer import normalize, enrich_with_ai

    cfg = load_config()
    store.init_db()
    content.init_content_db()

    # --- 1. live follower / channel numbers -----------------------------------
    try:
        content.refresh_all(cfg)
    except Exception as e:  # noqa: BLE001
        log(f"content.refresh_all failed: {e}", "WARN")

    followers = {}
    for p in ("instagram", "youtube", "facebook", "linkedin"):
        try:
            if p == "youtube":
                followers[p] = content.youtube_channel_stats().get("subs", 0)
            else:
                followers[p] = content.channel_stats(p).get("followers", 0)
        except Exception:  # noqa: BLE001
            followers[p] = 0
    yt = {}
    try:
        yt = content.youtube_channel_stats()
    except Exception:  # noqa: BLE001
        pass

    # --- 2. recent mentions (saved, a capped number AI-enriched) ---------------
    try:
        raw = poller._gather_raw(cfg)
    except Exception as e:  # noqa: BLE001
        log(f"gather mentions failed: {e}", "WARN")
        raw = []
    seen = set()
    norm = []
    for r in raw:
        m = normalize(r)
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        norm.append(m)

    def _key(m):
        return m.get("occurred_at") or ""
    norm.sort(key=_key, reverse=True)

    for i, m in enumerate(norm):
        if i < ENRICH_CAP and cfg.get("ai", {}).get("enabled"):
            try:
                enrich_with_ai(m, cfg)
            except Exception:  # noqa: BLE001
                pass
        store.save_mention(m)

    mentions = store.recent_mentions(limit=MAX_FEED)
    s = store.stats()
    nt = store.new_today_counts()

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "followers": followers,
        "youtube": yt,
        "mentions": mentions,
        "stats": s,
        "new_today": nt,
    }


def _update_history(followers):
    os.makedirs(DOCS, exist_ok=True)
    hist = []
    if os.path.exists(HISTORY):
        try:
            hist = json.load(open(HISTORY, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            hist = []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    hist = [h for h in hist if h.get("date") != today]  # one point per day (latest wins)
    hist.append({"date": today, **{k: int(v or 0) for k, v in followers.items()}})
    hist = hist[-120:]
    json.dump(hist, open(HISTORY, "w", encoding="utf-8"), indent=0)
    return hist


def _sparkline(points, w=220, h=44):
    vals = [p for p in points if p is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1
    n = len(vals)
    pts = []
    for i, v in enumerate(vals):
        x = round(i / (n - 1) * (w - 4) + 2, 1)
        y = round(h - 2 - (v - lo) / rng * (h - 6), 1)
        pts.append(f"{x},{y}")
    return (f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" preserveAspectRatio="none">'
            f'<polyline fill="none" stroke="#111" stroke-width="2" points="{" ".join(pts)}"/></svg>')


def _fmt(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "—"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


SENT_COLOR = {"positive": "#1a7f46", "neutral": "#8a8577", "negative": "#c0392b"}


def _render(data, hist):
    f = data["followers"]
    s = data["stats"]
    gen = data["generated_at"].replace("T", " ").replace("+00:00", " UTC")

    # KPI cards
    cards = []
    order = [("instagram", f.get("instagram", 0)), ("youtube", f.get("youtube", 0)),
             ("facebook", f.get("facebook", 0)), ("linkedin", f.get("linkedin", 0))]
    for p, v in order:
        if p == "linkedin" and not v:
            continue  # not connected yet — don't show a 0 card
        meta = PLAT[p]
        series = [h.get(p) for h in hist]
        spark = _sparkline(series)
        sub = "subscribers" if p == "youtube" else "followers"
        cards.append(f"""<div class="card">
          <div class="c-top"><span class="emo">{meta['emoji']}</span><span class="c-name">{meta['label']}</span></div>
          <div class="c-num">{_fmt(v)}</div>
          <div class="c-sub">{sub}</div>
          <div class="spark">{spark}</div>
        </div>""")

    # mention + sentiment summary
    by_sent = s.get("by_sentiment", {})
    total = s.get("total", 0)
    sent_bar = ""
    if total:
        segs = []
        for k in ("positive", "neutral", "negative"):
            c = by_sent.get(k, 0)
            if c:
                segs.append(f'<div class="seg" style="flex:{c};background:{SENT_COLOR[k]}" title="{k}: {c}"></div>')
        sent_bar = f'<div class="sentbar">{"".join(segs)}</div>'

    # feed
    rows = []
    for m in data["mentions"][:MAX_FEED]:
        src = (m.get("source") or "").lower()
        meta = PLAT.get(src, {"label": src.title() or "Web", "emoji": "🔔"})
        sent = (m.get("sentiment") or "").lower()
        dot = SENT_COLOR.get(sent, "#c9c3b4")
        who = html.escape(m.get("actor_name") or "Someone")
        txt = html.escape((m.get("text") or "").strip()[:240]) or "<em>(no text)</em>"
        when = (m.get("occurred_at") or m.get("captured_at") or "")[:10]
        link = m.get("permalink") or ""
        open_a = f'<a href="{html.escape(link)}" target="_blank" rel="noopener">open ↗</a>' if link else ""
        rows.append(f"""<div class="m">
          <div class="m-h"><span class="sdot" style="background:{dot}"></span>
            <span class="m-plat">{meta['emoji']} {meta['label']}</span>
            <span class="m-who">{who}</span><span class="m-when">{when}</span></div>
          <div class="m-txt">{txt}</div>
          <div class="m-f">{open_a}</div>
        </div>""")
    feed = "\n".join(rows) or '<div class="empty">No recent mentions captured in this run.</div>'

    new_today = data["new_today"].get("total", 0)

    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Recykal · Social Listening</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
 :root{{--ink:#111;--muted:#6b665a;--line:#e7e2d6;--bg:#faf8f2;--card:#fff}}
 *{{box-sizing:border-box}}
 body{{margin:0;font-family:Poppins,system-ui,sans-serif;background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased}}
 .wrap{{max-width:1040px;margin:0 auto;padding:28px 20px 60px}}
 header{{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-bottom:6px}}
 h1{{font-size:20px;font-weight:700;margin:0;letter-spacing:-.3px}}
 h1 .dot{{color:#1a7f46}}
 .upd{{font-size:12px;color:var(--muted)}}
 .live{{display:inline-block;width:8px;height:8px;border-radius:50%;background:#1a7f46;margin-right:5px;animation:p 2s infinite}}
 @keyframes p{{50%{{opacity:.35}}}}
 .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin:18px 0 10px}}
 .card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 16px 10px}}
 .c-top{{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:13px;font-weight:500}}
 .c-num{{font-size:34px;font-weight:700;line-height:1.1;margin-top:8px;letter-spacing:-1px}}
 .c-sub{{font-size:12px;color:var(--muted)}}
 .spark{{margin-top:8px;height:44px;opacity:.85}}
 .spark svg{{width:100%;height:44px}}
 .strip{{display:flex;gap:14px;flex-wrap:wrap;margin:14px 0 6px}}
 .pill{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;font-size:13px;color:var(--muted)}}
 .pill b{{color:var(--ink);font-size:18px;font-weight:700;display:block}}
 .sentbar{{display:flex;height:10px;border-radius:6px;overflow:hidden;margin-top:8px;min-width:160px;border:1px solid var(--line)}}
 .seg{{min-width:3px}}
 h2{{font-size:14px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:30px 0 12px;font-weight:600}}
 .m{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:13px 15px;margin-bottom:10px}}
 .m-h{{display:flex;align-items:center;gap:9px;font-size:12.5px;color:var(--muted);flex-wrap:wrap}}
 .sdot{{width:9px;height:9px;border-radius:50%;flex:none}}
 .m-plat{{font-weight:600;color:var(--ink)}}
 .m-who{{color:var(--ink)}} .m-when{{margin-left:auto}}
 .m-txt{{margin-top:7px;font-size:14px;line-height:1.5}}
 .m-f{{margin-top:7px;font-size:12px}} .m-f a{{color:#1a5fb4;text-decoration:none}}
 .empty{{color:var(--muted);padding:20px;text-align:center}}
 footer{{margin-top:34px;padding-top:16px;border-top:1px solid var(--line);font-size:12px;color:var(--muted);line-height:1.6}}
</style></head><body><div class="wrap">
<header>
  <h1>Recykal <span class="dot">·</span> Social Listening</h1>
  <div class="upd"><span class="live"></span>Live numbers · updated {gen}</div>
</header>
<p class="upd" style="margin:0 0 4px">Follower &amp; subscriber counts across Recykal's social channels, auto-refreshed by GitHub Actions.</p>

<div class="cards">{"".join(cards)}</div>

<div class="strip">
  <div class="pill"><b>{total}</b> mentions tracked</div>
  <div class="pill"><b>{new_today}</b> new today</div>
  <div class="pill">Sentiment{sent_bar}</div>
</div>

<h2>Recent mentions</h2>
{feed}

<footer>
  Auto-generated snapshot · read-only. Interactive case management (AI replies, assign/accept, SLA, response bank)
  runs in the live app. &nbsp;·&nbsp; Recykal Social Listening.
</footer>
</div></body></html>"""


def main():
    os.makedirs(DOCS, exist_ok=True)
    data = _collect()
    hist = _update_history(data["followers"])
    # trim mentions in data.json to keep it small
    data_json = dict(data)
    data_json["mentions"] = [
        {k: m.get(k) for k in ("source", "actor_name", "text", "sentiment", "priority",
                               "occurred_at", "permalink")}
        for m in data["mentions"][:MAX_FEED]
    ]
    json.dump(data_json, open(os.path.join(DOCS, "data.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    html_out = _render(data, hist)
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html_out)
    # .nojekyll so GitHub Pages serves files as-is
    open(os.path.join(DOCS, ".nojekyll"), "w").close()
    log(f"Static snapshot written to {DOCS} "
        f"(followers={data['followers']}, mentions={len(data['mentions'])})")
    print(f"OK -> {DOCS}/index.html")


if __name__ == "__main__":
    main()
