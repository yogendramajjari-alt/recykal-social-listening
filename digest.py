"""
Daily Slack digest: overall + new-today + day-wise + split-wise mention counts,
plus a Gemini AI summary of what people are saying about Recykal.

Send now (for testing):   python digest.py
The poller also fires this once a day at config.digest.hour_local.
"""
import requests

from common import load_config, log, now_utc
from store import (init_db, stats, new_today_counts, day_breakdown,
                   recent_mentions, get_meta, set_meta)

PLATFORM = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook",
            "youtube": "YouTube", "twitter": "X/Twitter"}


def _ai_summary(cfg, mentions):
    """Gemini summary of the day's mentions. Returns '' if AI off or it fails."""
    ai = cfg.get("ai", {})
    if not cfg.get("digest", {}).get("ai_summary") or not ai.get("enabled") or not ai.get("gemini_api_key"):
        return ""
    if not mentions:
        return "No new mentions in this period."
    bullets = []
    for m in mentions[:30]:
        t = (m.get("text") or "").replace("\n", " ")[:300]
        bullets.append(f"- [{PLATFORM.get(m.get('source'), m.get('source'))}] {m.get('actor_name','?')}: {t}")
    prompt = (
        "You are a brand-monitoring analyst for Recykal (a recycling / circular-economy "
        "B2B platform in India). Below are recent social-media mentions of Recykal across "
        "platforms. Write a concise 2-4 sentence executive summary of what people are "
        "saying: the themes, overall sentiment, and anything notable worth the team's "
        "attention. Be specific and plain. Do not use markdown headers.\n\n"
        + "\n".join(bullets)
    )
    try:
        model = ai.get("model", "gemini-flash-lite-latest")
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={ai['gemini_api_key']}")
        r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=40)
        if r.status_code == 200:
            return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        log(f"Digest AI call {r.status_code}: {r.text[:160]}", "WARN")
    except Exception as e:  # noqa: BLE001
        log(f"Digest AI failed: {e}", "WARN")
    return ""


def build_digest(cfg):
    """Return (blocks, fallback_text) for the Slack digest."""
    overall = stats()
    today = new_today_counts()
    days = day_breakdown(7)

    # mentions for the AI summary: everything captured today, else last 7 days' worth
    todays = [m for m in recent_mentions(300)
              if (m.get("captured_at") or "").startswith(today["date"])]
    ai_pool = todays or recent_mentions(30)
    ai = _ai_summary(cfg, ai_pool)

    date_str = now_utc().strftime("%d %b %Y")

    # split-wise lines (overall)
    def split_line(by):
        parts = [f"{PLATFORM.get(k, k)} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])]
        return "  ·  ".join(parts) if parts else "—"

    # day-wise lines
    day_lines = []
    for d in days:
        if d["total"] == 0:
            day_lines.append(f"{d['date']}:  0")
        else:
            sw = ", ".join(f"{PLATFORM.get(k, k)} {v}" for k, v in d["by_source"].items())
            day_lines.append(f"{d['date']}:  *{d['total']}*  ({sw})")

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": f"📊 Recykal Social Listening — Daily Digest"}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": date_str}]},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Overall mentions:*\n{overall['total']}"},
            {"type": "mrkdwn", "text": f"*New today:*\n{today['total']}"},
        ]},
        {"type": "section", "text": {"type": "mrkdwn",
            "text": f"*Split by platform (overall):*\n{split_line(overall['by_source'])}"}},
        {"type": "section", "text": {"type": "mrkdwn",
            "text": f"*New today by platform:*\n{split_line(today['by_source'])}"}},
        {"type": "section", "text": {"type": "mrkdwn",
            "text": "*Day-wise (last 7 days):*\n" + "\n".join(day_lines)}},
    ]

    # YouTube channel block (live own-channel numbers)
    try:
        from content import youtube_channel_stats, get_posts, init_content_db
        init_content_db()
        yt = youtube_channel_stats()
        if yt.get("subs"):
            prev = get_meta("yt_subs_last_digest")
            delta = ""
            if prev and str(prev).isdigit():
                d = yt["subs"] - int(prev)
                if d:
                    delta = f"  ({'+' if d > 0 else ''}{d:,} since last digest)"
            set_meta("yt_subs_last_digest", yt["subs"])
            vids = get_posts(200, platform="youtube")
            top = max(vids, key=lambda v: v["impressions"], default=None)
            yt_text = (f"*Subscribers:* {yt['subs']:,}{delta}\n"
                       f"*Videos:* {yt['video_count']} ({yt['shorts']} shorts · {yt['longs']} long)   "
                       f"*Views:* {yt['view_count']:,}   *Likes:* {yt['likes']:,}")
            if top:
                yt_text += f"\n*Top video:* {top['text'][:80]} — {top['impressions']:,} views"
            blocks.append({"type": "divider"})
            blocks.append({"type": "section",
                           "text": {"type": "mrkdwn", "text": f"*▶️ YouTube channel*\n{yt_text}"}})
    except Exception as e:  # noqa: BLE001
        log(f"Digest YouTube block failed: {e}", "WARN")

    # Case / SLA report (SOP §5)
    try:
        from cases import daily_report
        rep = daily_report()
        comp = f"{rep['sla_compliance']}%" if rep["sla_compliance"] is not None else "—"
        comp_icon = "🟢" if (rep["sla_compliance"] or 0) >= 90 else ("🟡" if (rep["sla_compliance"] or 0) >= 70 else "🔴")
        pr_open = rep["by_priority_open"]
        pr_line = "  ·  ".join(f"{k} {pr_open[k]}" for k in ("P1", "P2", "P3", "P4") if pr_open.get(k)) or "none open"
        case_text = (
            f"{comp_icon} *First-response SLA met:* {comp}  ({rep['sla_ok']}/{rep['sla_due']} on time)\n"
            f"*Open cases:* {rep['open']}   *Open complaints:* {rep['open_complaints']}   "
            f"*Overdue:* {rep['overdue']}\n"
            f"*New today:* {rep['new_today']}   *Resolved today:* {rep['resolved_today']}   "
            f"*P1 escalations today:* {rep['escalations']}   *Leads routed:* {rep['leads_routed']}\n"
            f"*Open by priority:* {pr_line}"
        )
        if rep["overdue_cases"]:
            od = "\n".join(
                f"• {c['case_id']} [{c.get('priority','?')}] {PLATFORM.get(c.get('platform'), c.get('platform') or '?')} — "
                f"{(c.get('text') or '')[:70]}" for c in rep["overdue_cases"])
            case_text += f"\n*⏰ Needs attention:*\n{od}"
        blocks.append({"type": "divider"})
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*🗂️ Case & SLA report*\n{case_text}"}})
    except Exception as e:  # noqa: BLE001
        log(f"Digest case/SLA block failed: {e}", "WARN")

    if ai:
        blocks.append({"type": "divider"})
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*🧠 AI summary:*\n{ai}"}})

    fallback = (f"Recykal Social Listening digest {date_str}: {overall['total']} overall, "
                f"{today['total']} new today.")
    return blocks, fallback


def send_digest(cfg):
    init_db()
    sc = cfg.get("slack", {})
    blocks, fallback = build_digest(cfg)
    if not sc.get("webhook_url"):
        log("Digest built but no Slack webhook configured.", "WARN")
        return False
    try:
        r = requests.post(sc["webhook_url"], json={"text": fallback, "blocks": blocks}, timeout=25)
        if r.status_code == 200:
            set_meta("last_digest_date", now_utc().strftime("%Y-%m-%d"))
            log("Daily digest sent to Slack.")
            return True
        log(f"Digest Slack POST {r.status_code}: {r.text[:160]}", "ERROR")
    except Exception as e:  # noqa: BLE001
        log(f"Digest send failed: {e}", "ERROR")
    return False


def maybe_send_scheduled(cfg):
    """Called from the poller loop: send once per day at/after digest.hour_local."""
    d = cfg.get("digest", {})
    if not d.get("enabled"):
        return
    import time
    local_hour = time.localtime().tm_hour
    today = now_utc().strftime("%Y-%m-%d")
    if local_hour >= int(d.get("hour_local", 9)) and get_meta("last_digest_date") != today:
        log("Digest hour reached — sending daily digest.")
        send_digest(cfg)


if __name__ == "__main__":
    send_digest(load_config())
