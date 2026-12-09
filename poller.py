"""
Main poller: fetch LinkedIn org notifications on an interval, keep only the
ones that mean someone talked about Recykal, dedupe, enrich, store, and
dispatch to Slack + email. Runs forever; safe to restart (state is in SQLite).

Modes:
  mock_mode true  -> uses mock_data.py (no LinkedIn calls) so you can see the
                     full pipeline working before the API is approved.
  mock_mode false -> hits the live organizationalEntityNotifications endpoint.

Run once (single pass, useful for testing / Task Scheduler):
    python poller.py --once
Run forever:
    python poller.py
Send a test mention through Slack+email right now:
    python poller.py --test-delivery
"""
import sys
import time

from common import load_config, log
from store import init_db, already_seen, save_mention, mark_delivered, set_meta, get_meta
from summarizer import normalize, enrich_with_ai, plain_text_summary
from notifiers.slack import send_slack
from notifiers.email import send_email


def _dispatch(mention, cfg):
    ok_slack = send_slack(mention, cfg)
    ok_email = send_email(mention, cfg)
    mark_delivered(mention["id"], slack=ok_slack, email=ok_email)
    channels = []
    if ok_slack:
        channels.append("slack")
    if ok_email:
        channels.append("email")
    log(f"Delivered {mention['id']} ({mention['kind']}) -> "
        f"{', '.join(channels) or 'stored only (no channel configured)'}")


def _gather_raw(cfg):
    """Pull raw mentions from every enabled source adapter and merge them.
    A failure in one source is logged and recorded but never stops the others."""
    from sources import REGISTRY
    items = []
    enabled = []
    for name, module in REGISTRY:
        if not module.is_enabled(cfg):
            continue
        enabled.append(name)
        try:
            raw = module.fetch(cfg)
            for r in raw:
                r.setdefault("source", name)
            items.extend(raw)
            set_meta(f"last_error_{name}", "")
        except Exception as e:  # noqa: BLE001
            log(f"[{name}] fetch failed: {e}", "ERROR")
            set_meta(f"last_error_{name}", str(e))
    set_meta("enabled_sources", ",".join(enabled))
    return items


def _occurred_epoch(s):
    """Best-effort parse of a mention's occurred_at into an epoch seconds value."""
    if not s:
        return None
    import datetime as _dt
    s = s.strip()
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        pass
    for fmt in ("%Y-%m-%d %H:%M UTC", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(s, fmt).timestamp()
        except Exception:  # noqa: BLE001
            pass
    return None


def run_once(cfg):
    init_db()
    raw_items = _gather_raw(cfg)
    set_meta("last_run", time.strftime("%Y-%m-%d %H:%M:%S"))

    # Only Slack-alert mentions that happened AFTER the monitor went live, so the
    # first live run doesn't blast years of historical tagged posts. Older ones
    # are still saved for the dashboard, just marked delivered (silent).
    cutoff = get_meta("alerts_since")
    if cutoff is None:
        cutoff = time.time()
        set_meta("alerts_since", cutoff)
    cutoff = float(cutoff)

    new_count = 0
    for raw in raw_items:
        mention = normalize(raw)
        if already_seen(mention["id"]):
            continue
        occ = _occurred_epoch(mention.get("occurred_at"))
        is_new = occ is None or occ >= cutoff
        if is_new:
            mention = enrich_with_ai(mention, cfg)
            save_mention(mention)
            # AI relevance filter: keep irrelevant ones on the dashboard but don't Slack
            if cfg.get("ai", {}).get("enabled") and mention.get("relevant") is False:
                mark_delivered(mention["id"], slack=True, email=True)
                log(f"Filtered as off-topic [{mention['source']}]: {(mention.get('text') or '')[:60]}")
            else:
                log(f"NEW MENTION [{mention['source']}]:\n" + plain_text_summary(mention))
                _dispatch(mention, cfg)
                new_count += 1
                # SOP: open a case for actionable mentions (not routine appreciation).
                # Only case CONFIRMED-RECENT content: we must have a parseable date that
                # is at/after go-live AND within max_age_days. Undated or old content
                # (e.g. a 3-year-old video resurfacing) shows on the dashboard but never
                # opens a case.
                max_age_days = cfg.get("cases", {}).get("max_age_days", 30)
                recent = (occ is not None and occ >= cutoff
                          and (time.time() - occ) <= max_age_days * 86400)
                try:
                    from cases import create_case, is_lead, mark_lead_routed, get_case
                    cid = create_case(mention) if recent else None
                    if not recent:
                        log(f"No case (not confirmed-recent) [{mention['source']}] "
                            f"occurred={mention.get('occurred_at') or 'unknown'}")
                    if cid:
                        log(f"Case {cid} opened [{mention.get('priority')}/{mention.get('category')}] {mention['source']}")
                    # SOP §7: auto-route business/partnership leads to Sales (once) —
                    # only for confirmed-recent mentions, never old resurfaced content.
                    if recent and is_lead(mention):
                        already = get_case(cid).get("lead_routed_at") if cid else None
                        if not already:
                            from notifiers.slack import send_lead
                            if send_lead(mention, cfg, case_id=cid):
                                if cid:
                                    mark_lead_routed(cid)
                                log(f"Lead routed to Sales [{mention['source']}] {cid or ''}")
                except Exception as e:  # noqa: BLE001
                    log(f"Case create/route failed: {e}", "WARN")
        else:
            save_mention(mention)  # historical — dashboard only, no Slack
            mark_delivered(mention["id"], slack=True, email=True)
    log(f"Pass complete: {new_count} new alert(s) from {len(raw_items)} across all sources.")
    set_meta("last_new_count", new_count)
    return new_count


def run_forever(cfg):
    interval = cfg["poller"].get("interval_seconds", 180)
    mode = "MOCK" if cfg["poller"].get("mock_mode", True) else "LIVE"
    log(f"Starting Recykal LinkedIn Mention poller in {mode} mode "
        f"(every {interval}s). Ctrl+C to stop.")
    while True:
        run_once(cfg)
        try:
            from spike import check_spike
            check_spike(cfg)
        except Exception as e:  # noqa: BLE001
            log(f"Spike check failed: {e}", "WARN")
        try:
            from digest import maybe_send_scheduled
            maybe_send_scheduled(cfg)
        except Exception as e:  # noqa: BLE001
            log(f"Digest check failed: {e}", "WARN")
        try:
            from content import maybe_refresh_scheduled
            maybe_refresh_scheduled(cfg)
        except Exception as e:  # noqa: BLE001
            log(f"Content refresh check failed: {e}", "WARN")
        time.sleep(interval)


def test_delivery(cfg):
    """Push one sample mention through Slack + email immediately."""
    from mock_data import sample_notifications
    init_db()
    m = normalize(sample_notifications()[0])
    m = enrich_with_ai(m, cfg)
    log("Sending test mention through configured channels...")
    ok_slack = send_slack(m, cfg)
    ok_email = send_email(m, cfg, subject_prefix="[TEST] LinkedIn mention")
    log(f"Slack: {'sent' if ok_slack else 'skipped/failed'} | "
        f"Email: {'sent' if ok_email else 'skipped/failed'}")


if __name__ == "__main__":
    cfg = load_config()
    args = sys.argv[1:]
    if "--content" in args:
        from content import refresh_all
        refresh_all(cfg)
    elif "--digest" in args:
        from digest import send_digest
        send_digest(cfg)
    elif "--test-delivery" in args:
        test_delivery(cfg)
    elif "--once" in args:
        run_once(cfg)
    else:
        try:
            run_forever(cfg)
        except KeyboardInterrupt:
            log("Stopped.")
