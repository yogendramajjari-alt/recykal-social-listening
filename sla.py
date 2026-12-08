"""
SLA engine (Social Media Monitoring SOP §3).

First-response targets by priority, with the SOP clock rules:
- P1 runs in ELAPSED time from detection, 24/7 (including after hours).
- P2–P4 run on BUSINESS time: the clock starts/resumes only inside published
  coverage hours (and skips holidays); after-hours arrivals start at the next
  support window.

All stored times are UTC ISO; coverage is configured in local (IST) hours.
"""
from datetime import datetime, timedelta, timezone

# weekday() → 0=Mon … 6=Sun. Hours are local (IST). null/None = closed day.
DEFAULTS = {
    "enabled": True,
    "tz_offset_hours": 5.5,                       # IST
    "first_response_minutes": {"P1": 30, "P2": 30, "P3": 60, "P4": 240},
    "accept_minutes": {"P1": 15, "P2": 30, "P3": 60, "P4": 120},
    "coverage": {"0": [9, 18], "1": [9, 18], "2": [9, 18], "3": [9, 18],
                 "4": [9, 18], "5": [9, 13], "6": None},
    "holidays": [],                                # ["2026-12-25", ...]
}


def cfg_sla(cfg):
    c = dict(DEFAULTS)
    c.update(cfg.get("sla") or {})
    return c


def _parse(ts):
    """Parse an ISO timestamp to a naive UTC datetime. A tz-aware input is
    converted to UTC; a naive input is ASSUMED to already be UTC (not shifted
    to system-local, which would skew every SLA clock)."""
    if not ts:
        return None
    dt = None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        for f in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                dt = datetime.strptime(ts[:19], f); break
            except Exception:  # noqa: BLE001
                pass
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _windows(day_local, cov, holidays):
    if day_local.strftime("%Y-%m-%d") in holidays:
        return []
    w = cov.get(str(day_local.weekday()))
    if not w:
        return []
    return [(day_local.replace(hour=int(w[0]), minute=0, second=0, microsecond=0),
             day_local.replace(hour=int(w[1]), minute=0, second=0, microsecond=0))]


def _add_business_minutes(start_local, minutes, cov, holidays):
    remaining = float(minutes)
    cur = start_local
    for _ in range(500):
        day = cur.replace(hour=0, minute=0, second=0, microsecond=0)
        for ws, we in _windows(day, cov, holidays):
            seg = max(cur, ws)
            if seg >= we:
                continue
            avail = (we - seg).total_seconds() / 60
            if remaining <= avail:
                return seg + timedelta(minutes=remaining)
            remaining -= avail
        cur = day + timedelta(days=1)
    return cur


def _due(cfg, priority, start_utc_iso, minutes_map, default_mins):
    """Generic deadline: P1 runs 24/7 elapsed, P2-P4 on business time."""
    c = cfg_sla(cfg)
    if not c.get("enabled"):
        return None
    start = _parse(start_utc_iso) or datetime.utcnow()
    priority = (priority or "P4").upper()
    mins = (minutes_map or {}).get(priority, default_mins)
    off = float(c["tz_offset_hours"])
    if priority == "P1":  # elapsed, 24/7
        return (start + timedelta(minutes=mins)).isoformat()
    start_local = start + timedelta(hours=off)
    due_local = _add_business_minutes(start_local, mins, c["coverage"], set(c.get("holidays", [])))
    return (due_local - timedelta(hours=off)).isoformat()


def first_response_due(cfg, priority, received_utc_iso):
    """Return the first-response deadline (UTC ISO) for a case, or None if SLA off."""
    c = cfg_sla(cfg)
    return _due(cfg, priority, received_utc_iso, c.get("first_response_minutes"), 240)


def accept_due(cfg, priority, assigned_utc_iso):
    """Return the owner-acceptance deadline (UTC ISO), or None if SLA off."""
    c = cfg_sla(cfg)
    return _due(cfg, priority, assigned_utc_iso, c.get("accept_minutes"), 120)


def sla_state(due_iso, first_response_iso):
    """('responded'|'breached'|'due'|'none', minutes_left_if_due_or_over_if_breached)."""
    if first_response_iso:
        return ("responded", 0)
    due = _parse(due_iso)
    if not due:
        return ("none", 0)
    delta = (due - datetime.utcnow()).total_seconds() / 60
    if delta < 0:
        return ("breached", int(-delta))
    return ("due", int(delta))


def fmt_mins(m):
    m = int(m)
    if m < 60:
        return f"{m}m"
    h, mm = divmod(m, 60)
    if h < 24:
        return f"{h}h {mm}m" if mm else f"{h}h"
    d, hh = divmod(h, 24)
    return f"{d}d {hh}h"
