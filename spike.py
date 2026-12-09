"""
Spike / crisis detection (proactive alerting).

Watches the rate of incoming mentions and the rate of NEGATIVE mentions against
a rolling 7-day baseline. When either suddenly jumps, it fires one Slack alert
(to the urgent webhook if set) — so the team hears about something going viral,
good or bad, before it's a fire. A cooldown prevents repeat spam.

Tunable in config.json -> "spike".
"""
import sqlite3
from datetime import timedelta

import requests

from common import DB_PATH, now_utc, log
from store import get_meta, set_meta

DEFAULTS = {
    "enabled": True,
    "window_minutes": 60,        # size of the "recent" window
    "baseline_days": 7,          # history to average for the baseline
    "volume_multiplier": 3.0,    # spike if window volume >= baseline * this
    "min_volume": 5,             # ...and at least this many (ignores tiny numbers)
    "neg_min": 3,                # OR this many negative mentions in the window
    "neg_share": 0.5,            # ...and negatives are >= this share of the window
    "cooldown_minutes": 180,     # don't re-alert within this period
}


def _cfg(cfg):
    c = dict(DEFAULTS)
    c.update(cfg.get("spike") or {})
    return c


def _count(con, start_iso, end_iso, negative_only=False):
    q = "SELECT COUNT(*) FROM mentions WHERE captured_at >= ? AND captured_at < ?"
    args = [start_iso, end_iso]
    if negative_only:
        q += " AND sentiment = 'negative'"
    return con.execute(q, args).fetchone()[0]


def check_spike(cfg, force=False):
    """Evaluate the latest window. Returns a dict describing a spike (and alerts),
    or None if nothing notable. Safe to call every poll pass."""
    c = _cfg(cfg)
    if not c.get("enabled"):
        return None

    now = now_utc()
    win = int(c["window_minutes"])
    w_start = (now - timedelta(minutes=win)).isoformat()
    now_iso = now.isoformat()

    with sqlite3.connect(DB_PATH) as con:
        cur_vol = _count(con, w_start, now_iso)
        cur_neg = _count(con, w_start, now_iso, negative_only=True)
        # baseline: average window-sized bucket over the baseline period
        base_start = (now - timedelta(days=int(c["baseline_days"]))).isoformat()
        base_total = _count(con, base_start, w_start)
    buckets = max(1, int(c["baseline_days"]) * 24 * 60 / win)
    baseline = base_total / buckets

    volume_spike = cur_vol >= max(baseline * float(c["volume_multiplier"]), int(c["min_volume"]))
    neg_spike = cur_neg >= int(c["neg_min"]) and cur_vol and (cur_neg / cur_vol) >= float(c["neg_share"])

    if not (volume_spike or neg_spike) and not force:
        return None

    # cooldown
    last = get_meta("last_spike_alert", "")
    if last and not force:
        try:
            from datetime import datetime
            prev = datetime.fromisoformat(last.replace("Z", "+00:00"))
            if (now - prev).total_seconds() < int(c["cooldown_minutes"]) * 60:
                return None
        except Exception:  # noqa: BLE001
            pass

    kind = "negativity" if neg_spike and not volume_spike else ("volume" if volume_spike and not neg_spike else "volume + negativity")
    info = {"kind": kind, "window_min": win, "volume": cur_vol, "negative": cur_neg,
            "baseline": round(baseline, 1)}
    _alert(cfg, info)
    set_meta("last_spike_alert", now_iso)
    set_meta("last_spike_info", f"{kind}: {cur_vol} in {win}m ({cur_neg} neg) vs ~{round(baseline,1)} baseline @ {now_iso[:16]}")
    log(f"SPIKE detected ({kind}): {cur_vol} mentions / {cur_neg} neg in {win}m vs baseline {round(baseline,1)}", "WARN")
    return info


def _alert(cfg, info):
    sc = cfg.get("slack", {})
    target = sc.get("urgent_webhook") or sc.get("webhook_url")
    if not sc.get("enabled") or not target:
        return
    emoji = "🔴" if "negativity" in info["kind"] else "📈"
    blocks = [
        {"type": "section", "text": {"type": "mrkdwn",
            "text": f"{emoji} <!channel> *Mention SPIKE detected — {info['kind']}*"}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Last {info['window_min']} min:*\n{info['volume']} mentions"},
            {"type": "mrkdwn", "text": f"*Negative:*\n{info['negative']}"},
            {"type": "mrkdwn", "text": f"*Normal (baseline):*\n~{info['baseline']} / window"},
            {"type": "mrkdwn", "text": "*Action:*\nCheck the dashboard — something may be going viral or escalating."},
        ]},
        {"type": "actions", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": "Open dashboard"},
             "url": f"http://127.0.0.1:{cfg.get('dashboard',{}).get('port',8660)}/", "style": "primary"}]},
        {"type": "divider"},
    ]
    try:
        requests.post(target, json={"text": f"Mention spike: {info['volume']} in {info['window_min']}m "
                                            f"({info['negative']} negative)", "blocks": blocks}, timeout=20)
    except Exception as e:  # noqa: BLE001
        log(f"Spike alert send failed: {e}", "WARN")


if __name__ == "__main__":
    from common import load_config
    print(check_spike(load_config(), force=True))
