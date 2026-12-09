"""Local dashboard for the Recykal LinkedIn Mention Monitor.
  http://127.0.0.1:8660
Shows mention history, delivery status, poller health, and a button to run a
single poll pass on demand."""
from flask import Flask, render_template, jsonify, redirect, url_for, request

from common import load_config, log
from store import (init_db, recent_mentions, stats, get_meta,
                   new_today_counts, day_breakdown, calendar_counts)
from sources import REGISTRY, META
import poller
import calendar as _cal
import content as content_mod
import cases as cases_mod
import responses as responses_mod

app = Flask(__name__)
# pick up template edits without a full process restart
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True


def _maybe_start_poller():
    """On a single-service host (Render free tier) run the poller inside the web
    process as a daemon thread. Enable with env RUN_POLLER=1. Guarded so only one
    thread ever starts, even under gunicorn with multiple imports."""
    import os
    import threading
    if os.environ.get("RUN_POLLER") != "1":
        return
    if getattr(_maybe_start_poller, "_started", False):
        return
    _maybe_start_poller._started = True

    def _loop():
        try:
            init_db()
            poller.run_forever(load_config())
        except Exception as e:  # noqa: BLE001
            log(f"Background poller stopped: {e}", "ERROR")

    threading.Thread(target=_loop, name="poller", daemon=True).start()
    log("Background poller thread started (RUN_POLLER=1).")


# start it at import time so it also runs under gunicorn (Render)
_maybe_start_poller()


@app.route("/")
def index():
    cfg = load_config()
    init_db()
    source = request.args.get("source") or None
    mentions = recent_mentions(300, source=source)

    sources_status = []
    for name, module in REGISTRY:
        sources_status.append({
            "name": name,
            "label": META[name]["label"],
            "icon": META[name]["icon"],
            "enabled": module.is_enabled(cfg),
            "error": get_meta(f"last_error_{name}", ""),
        })

    health = {
        "mode": "MOCK" if cfg["poller"].get("mock_mode", True) else "LIVE",
        "last_run": get_meta("last_run", "never"),
        "last_new_count": get_meta("last_new_count", "0"),
        "interval": cfg["poller"].get("interval_seconds", 180),
        "slack": cfg["slack"].get("enabled") and bool(cfg["slack"].get("webhook_url")),
        "email": cfg["email"].get("enabled") and bool(cfg["email"].get("resend_api_key")),
        "ai": cfg.get("ai", {}).get("enabled") and bool(cfg.get("ai", {}).get("gemini_api_key")),
    }
    # analytics
    today = new_today_counts()
    days = day_breakdown(14)
    cal_counts, cal_year, cal_month = calendar_counts()
    cal_weeks = _cal.Calendar(firstweekday=6).monthdayscalendar(cal_year, cal_month)  # Sun-first
    cal_max = max(cal_counts.values()) if cal_counts else 0
    analytics = {
        "today": today,
        "days": days,
        "cal_weeks": cal_weeks,
        "cal_counts": cal_counts,
        "cal_max": cal_max,
        "cal_label": f"{_cal.month_name[cal_month]} {cal_year}",
    }

    return render_template("index.html", mentions=mentions, stats=stats(),
                           health=health, sources=sources_status,
                           active_source=source, meta=META, analytics=analytics)


@app.route("/content")
def content_page():
    cfg = load_config()
    content_mod.init_content_db()
    posts = content_mod.get_posts(100)
    summary = content_mod.content_summary()
    totals = {
        "posts": sum(s["posts"] for s in summary.values()),
        "impressions": sum((s["imp"] or 0) for s in summary.values()),
        "likes": sum((s["likes"] or 0) for s in summary.values()),
        "comments": sum((s["comments"] or 0) for s in summary.values()),
        "shares": sum((s["shares"] or 0) for s in summary.values()),
    }
    ig_age = content_mod.get_audience("instagram", "age")
    ig_city = content_mod.get_audience("instagram", "city")
    li_impressions = sum(p["impressions"] for p in posts if p["platform"] == "linkedin")
    health = {"mode": "MOCK" if cfg["poller"].get("mock_mode", True) else "LIVE",
              "last_refresh": get_meta("last_content_refresh", "never")}
    return render_template("content.html", posts=posts, summary=summary, totals=totals,
                           ig_age=ig_age, ig_city=ig_city, li_impressions=li_impressions,
                           meta=META, health=health)


@app.route("/content/refresh", methods=["POST"])
def content_refresh():
    content_mod.refresh_all(load_config())
    return redirect(url_for("content_page"))


@app.route("/platform/<name>")
def platform_detail(name):
    if name not in META:
        return redirect(url_for("index"))
    cfg = load_config()
    content_mod.init_content_db()
    mode = "LIVE" if not cfg["poller"].get("mock_mode", True) else "MOCK"

    if name == "youtube":
        stats = content_mod.youtube_channel_stats()
        vids = content_mod.get_posts(200, platform="youtube")
        shorts = [v for v in vids if v.get("subtype") == "short"]
        longs = [v for v in vids if v.get("subtype") != "short"]
        return render_template("youtube_detail.html", stats=stats, vids=vids,
                               shorts=shorts, longs=longs, meta=META, mode=mode,
                               last_refresh=get_meta("last_content_refresh", "on next poll"))

    # generic per-platform detail: follower count + its own-content posts + mentions
    # stats/totals cover the full history; the table shows the top posts (kept light).
    posts = content_mod.get_posts(200, platform=name)
    mentions = recent_mentions(100, source=name)
    stats = content_mod.channel_stats(name)
    ig_age = content_mod.get_audience(name, "age") if name == "instagram" else []
    ig_city = content_mod.get_audience(name, "city") if name == "instagram" else []
    tok = {"instagram": cfg.get("instagram", {}).get("access_token"),
           "facebook": cfg.get("facebook", {}).get("page_access_token"),
           "linkedin": cfg.get("linkedin", {}).get("access_token")}.get(name)
    sample = not bool(tok)
    return render_template("platform_detail.html", name=name, label=META[name]["label"],
                           posts=posts, mentions=mentions, stats=stats, sample=sample,
                           ig_age=ig_age, ig_city=ig_city, meta=META, mode=mode)


@app.route("/cases")
def cases_page():
    status = request.args.get("status") or None
    priority = request.args.get("priority") or None
    cases = cases_mod.get_cases(status=status, priority=priority, limit=400)
    for c in cases:
        c["suggestions"] = responses_mod.for_case(
            category=c.get("category"), sentiment=c.get("sentiment"), name=c.get("handle"))
    return render_template("cases.html", cases=cases, stats=cases_mod.case_stats(),
                           statuses=cases_mod.STATUSES, meta=META, roster=cases_mod.roster(),
                           active_status=status, active_priority=priority)


@app.route("/leads")
def leads_page():
    leads = cases_mod.get_leads(300)
    routed = sum(1 for l in leads if l["routed"])
    return render_template("leads.html", leads=leads, meta=META,
                           total=len(leads), routed=routed, pending=len(leads) - routed)


@app.route("/leads/route", methods=["POST"])
def leads_route():
    cid = request.form.get("case_id")
    if cid:
        c = cases_mod.get_case(cid)
        if c:
            from notifiers.slack import send_lead
            mention = {"source": c.get("platform"), "actor_name": c.get("handle"),
                       "actor_url": c.get("url"), "text": c.get("text"),
                       "permalink": c.get("url"), "why": c.get("notes")}
            if send_lead(mention, load_config(), case_id=cid):
                cases_mod.mark_lead_routed(cid)
    return redirect(request.form.get("back") or url_for("leads_page"))


@app.route("/cases/assign", methods=["POST"])
def cases_assign():
    cid = request.form.get("case_id")
    owner = request.form.get("owner")
    if cid and owner:
        cases_mod.assign_case(cid, owner, team=request.form.get("team") or None)
    return redirect(request.form.get("back") or url_for("cases_page"))


@app.route("/cases/accept", methods=["POST"])
def cases_accept():
    cid = request.form.get("case_id")
    if cid:
        cases_mod.accept_case(cid, by=request.form.get("by") or None)
    return redirect(request.form.get("back") or url_for("cases_page"))


@app.route("/responses")
def responses_page():
    return render_template("responses.html", categories=responses_mod.all_categories(), meta=META)


@app.route("/cases/ai-draft", methods=["POST"])
def cases_ai_draft():
    cid = request.form.get("case_id") or (request.json or {}).get("case_id")
    c = cases_mod.get_case(cid) if cid else None
    if not c:
        return jsonify({"ok": False, "error": "case not found"}), 404
    try:
        draft = responses_mod.draft_reply(c, load_config())
    except Exception as e:  # noqa: BLE001
        log(f"AI draft failed: {e}", "ERROR")
        return jsonify({"ok": False, "error": str(e)}), 500
    if not draft:
        return jsonify({"ok": False, "error": "AI unavailable or returned nothing"}), 200
    return jsonify({"ok": True, "draft": draft})


@app.route("/cases/update", methods=["POST"])
def cases_update():
    cid = request.form.get("case_id")
    if cid:
        fields = {k: (request.form.get(k) or None) for k in
                  ("status", "owner", "team", "next_update_due", "resolution_estimate",
                   "closure_reason", "final_action", "notes")}
        cases_mod.update_case(cid, **{k: v for k, v in fields.items() if v})
    return redirect(request.form.get("back") or url_for("cases_page"))


@app.route("/api/mentions")
def api_mentions():
    return jsonify(recent_mentions(300))


@app.route("/run-now", methods=["POST"])
def run_now():
    cfg = load_config()
    try:
        poller.run_once(cfg)
    except Exception as e:  # noqa: BLE001
        log(f"run-now failed: {e}", "ERROR")
    return redirect(url_for("index"))


@app.route("/test-delivery", methods=["POST"])
def test_delivery():
    cfg = load_config()
    poller.test_delivery(cfg)
    return redirect(url_for("index"))


if __name__ == "__main__":
    import os
    cfg = load_config()
    d = cfg.get("dashboard", {})
    init_db()
    # On a host (Render) bind 0.0.0.0 and the injected $PORT; locally keep 127.0.0.1:8660
    port = int(os.environ.get("PORT", d.get("port", 8660)))
    host = "0.0.0.0" if os.environ.get("PORT") else d.get("host", "127.0.0.1")
    log(f"Dashboard on http://{host}:{port}")
    app.run(host=host, port=port, debug=False)
