"""
Build a STATIC public snapshot of the Social Listening dashboard for GitHub Pages.

This renders the REAL dashboard (the same Flask templates + premium.css the live app
serves) into flat HTML files, populated with live data, so the hosted page looks exactly
like the app. It is READ-ONLY: server actions (Poll now, assign/accept, AI draft, Slack
test) are neutralised, since GitHub Pages cannot run the Flask backend. The fully
interactive dashboard runs in the live app (laptop / tunnel).

Pipeline (runs in a fresh GitHub Actions runner, no prior DB needed):
  1. fetch live follower numbers + recent mentions into the DBs (_collect)
  2. render /, /cases, /leads, /responses, /content, /platform/<each> via the test client
  3. rewrite /static -> static, nav routes -> flat .html files, disable POST forms
  4. copy static/ -> docs/static/, write docs/*.html + data.json + .nojekyll

Run locally:  python build_static.py
In CI:        the workflow sets the API keys as env vars; common._overlay_env picks
              them up, so no secrets ever live in the repo.
"""
import json
import os
import re
import shutil
from datetime import datetime, timezone

from common import load_config, log

# mark this as the static/public build so the dashboard hides login prompts
os.environ["STATIC_BUILD"] = "1"

BASE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(BASE, "docs")
STATIC_SRC = os.path.join(BASE, "static")
HISTORY = os.path.join(DOCS, "history.json")
# Accumulating mention history (committed, NOT served by Pages) so each hosted
# build seeds from prior runs instead of starting from an empty DB.
SNAPSHOT = os.path.join(BASE, "data", "mentions_snapshot.json")
MAX_FEED = 80          # mentions kept in data.json
ENRICH_CAP = 50        # how many to run AI sentiment on per build (cost guard)


def _load_snapshot():
    try:
        with open(SNAPSHOT, encoding="utf-8") as f:
            import json as _json
            return _json.load(f)
    except Exception:  # noqa: BLE001
        return []


def _save_snapshot(rows):
    import json as _json
    os.makedirs(os.path.dirname(SNAPSHOT), exist_ok=True)
    with open(SNAPSHOT, "w", encoding="utf-8") as f:
        _json.dump(rows, f, ensure_ascii=False, indent=0)

# server route -> flat static filename
ROUTE_FILE = {
    "/": "index.html",
    "/cases": "cases.html",
    "/leads": "leads.html",
    "/responses": "responses.html",
    "/content": "content.html",
}


def _collect():
    """Populate the DBs with live numbers + recent mentions; return a small data dict."""
    import store
    import content
    import poller
    from summarizer import normalize, enrich_with_ai

    cfg = load_config()
    store.init_db()
    content.init_content_db()

    # Seed from the committed snapshot so history accumulates across hosted builds
    # (the CI DB starts empty each run). The 30-day display filter still applies.
    seeded = store.import_snapshot(_load_snapshot())
    if seeded:
        log(f"snapshot: seeded {seeded} prior mention(s) before this gather")

    # --- live follower / channel numbers --------------------------------------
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

    # --- recent mentions (capped AI enrichment) -------------------------------
    try:
        raw = poller._gather_raw(cfg)
    except Exception as e:  # noqa: BLE001
        log(f"gather mentions failed: {e}", "WARN")
        raw = []
    seen, norm = set(), []
    for r in raw:
        m = normalize(r)
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        norm.append(m)
    norm.sort(key=lambda m: m.get("occurred_at") or "", reverse=True)
    for i, m in enumerate(norm):
        if i < ENRICH_CAP and cfg.get("ai", {}).get("enabled"):
            try:
                enrich_with_ai(m, cfg)
            except Exception:  # noqa: BLE001
                pass
        store.save_mention(m)

    # Write the accumulated history back out for the next build to seed from.
    try:
        snap = store.export_snapshot()
        _save_snapshot(snap)
        log(f"snapshot: saved {len(snap)} total mention(s) to {SNAPSHOT}")
    except Exception as e:  # noqa: BLE001
        log(f"snapshot save failed: {e}", "WARN")

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "followers": followers,
        "mentions": store.recent_mentions(limit=MAX_FEED),
        "stats": store.stats(),
        "new_today": store.new_today_counts(),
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
    hist = [h for h in hist if h.get("date") != today]
    hist.append({"date": today, **{k: int(v or 0) for k, v in followers.items()}})
    json.dump(hist[-120:], open(HISTORY, "w", encoding="utf-8"), indent=0)


# --- static rewriting ---------------------------------------------------------
_BANNER = (
    '<div style="position:fixed;bottom:14px;right:14px;z-index:9999;background:#2e2a22;'
    'color:#f7f1e6;font:600 12px Poppins,sans-serif;padding:8px 14px;border-radius:30px;'
    'box-shadow:0 6px 20px rgba(0,0,0,.25)">🔒 Read-only · updates automatically twice a day</div>'
)


def _rewrite(html_text, platforms):
    """Turn a server-rendered page into a self-contained static file."""
    h = html_text
    # assets: /static/x -> static/x
    h = h.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    # per-platform nav links  /platform/<name>[?..] -> platform-<name>.html
    for name in platforms:
        h = re.sub(r'href="/platform/' + re.escape(name) + r'(\?[^"]*)?"',
                   f'href="platform-{name}.html"', h)
    # main nav routes (drop any query string) -> flat files
    for route, fname in ROUTE_FILE.items():
        if route == "/":
            h = re.sub(r'href="/(\?[^"]*)?"', 'href="index.html"', h)
        else:
            h = re.sub(r'href="' + re.escape(route) + r'(\?[^"]*)?"', f'href="{fname}"', h)
    # neutralise POST forms (Poll now, test delivery, assign/accept, refresh, etc.)
    h = re.sub(r'(<form\b[^>]*\bmethod="post")', r'\1 onsubmit="return false"', h, flags=re.I)
    # kill the 90s auto-reload (static page; nothing to refresh)
    h = h.replace("location.reload();", "void 0;")
    # read-only badge
    h = h.replace("</body>", _BANNER + "</body>")
    return h


def _render_pages(platforms):
    """Render every GET page via the Flask test client (auth bypassed) and write flat files."""
    import dashboard  # imports the app; poller thread stays off (RUN_POLLER unset)
    app = dashboard.app
    client = app.test_client()
    # The static snapshot is the PUBLIC, view-only mirror: render with no editor
    # session so Reply buttons and reply text are never baked into the public files.
    # (Editors reply from the live app at the hosted URL after an email-OTP login.)

    targets = [(r, f) for r, f in ROUTE_FILE.items()]
    targets += [(f"/platform/{n}", f"platform-{n}.html") for n in platforms]

    written = []
    for route, fname in targets:
        try:
            resp = client.get(route, follow_redirects=True)
            body = resp.get_data(as_text=True)
            if resp.status_code != 200 or "<html" not in body.lower():
                log(f"skip {route}: status {resp.status_code}", "WARN")
                continue
            out = _rewrite(body, platforms)
            with open(os.path.join(DOCS, fname), "w", encoding="utf-8") as fh:
                fh.write(out)
            written.append(fname)
        except Exception as e:  # noqa: BLE001
            log(f"render {route} failed: {e}", "WARN")
    return written


def main():
    os.makedirs(DOCS, exist_ok=True)

    # which platform pages to render (keeps the sidebar links alive)
    from sources import META
    platforms = list(META.keys())

    data = _collect()
    _update_history(data["followers"])

    # copy the real stylesheet + logos the templates reference
    os.makedirs(os.path.join(DOCS, "static"), exist_ok=True)
    for name in os.listdir(STATIC_SRC):
        src = os.path.join(STATIC_SRC, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(DOCS, "static", name))

    written = _render_pages(platforms)

    # a small machine-readable snapshot for anyone who wants the raw numbers
    data_json = {
        "generated_at": data["generated_at"],
        "followers": data["followers"],
        "stats": data["stats"],
        "new_today": data["new_today"],
        "mentions": [
            {k: m.get(k) for k in ("source", "actor_name", "text", "sentiment",
                                   "priority", "occurred_at", "permalink")}
            for m in data["mentions"][:MAX_FEED]
        ],
    }
    json.dump(data_json, open(os.path.join(DOCS, "data.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    open(os.path.join(DOCS, ".nojekyll"), "w").close()
    log(f"Static dashboard written to {DOCS} (pages={written}, "
        f"followers={data['followers']}, mentions={data['stats'].get('total')})")
    print(f"OK -> {DOCS} ({len(written)} pages: {', '.join(written)})")


if __name__ == "__main__":
    main()
