"""
Case tracker (Social Media Monitoring SOP §4).

Every actionable mention becomes a Case with the SOP's required fields and a
status lifecycle. Routine appreciation (P4) is NOT cased — it's aggregated as a
plain mention. Backed by the same mentions.db.
"""
import sqlite3
from contextlib import contextmanager

from common import DB_PATH, now_utc, load_config
import sla

STATUSES = ["New", "Acknowledged", "Assigned", "In progress",
            "Awaiting", "Resolved", "Closed", "Closed no response"]
OPEN_STATUSES = ["New", "Acknowledged", "Assigned", "In progress", "Awaiting"]

# default resolution team by AI category (owner can override)
TEAM_BY_CATEGORY = {
    "complaint": "Support", "payment": "Finance / Support", "technical": "Tech / Product",
    "product": "Customer Success", "onboarding": "Customer Success", "business": "Sales",
    "campaign": "Marketing", "careers": "People & Culture", "media": "Marketing / PR",
    "general": "Support", "appreciation": "Marketing", "other": "Support",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    case_id         TEXT PRIMARY KEY,
    mention_id      TEXT UNIQUE,
    platform        TEXT, url TEXT, handle TEXT, text TEXT,
    category        TEXT, priority TEXT, team TEXT, sentiment TEXT,
    detection_time  TEXT,   -- when we captured it
    receipt_time    TEXT,   -- when the interaction occurred
    first_response_time   TEXT,
    first_response_due    TEXT,
    owner           TEXT, owner_acceptance_time TEXT, assigned_at TEXT,
    status          TEXT DEFAULT 'New',
    next_update_due TEXT,
    resolution_estimate TEXT,
    final_action    TEXT, closure_reason TEXT, notes TEXT,
    lead_routed_at  TEXT,
    created_at      TEXT, updated_at TEXT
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


def init_cases_db():
    with _conn() as con:
        con.executescript(SCHEMA)
        cols = [r[1] for r in con.execute("PRAGMA table_info(cases)").fetchall()]
        if "first_response_due" not in cols:
            con.execute("ALTER TABLE cases ADD COLUMN first_response_due TEXT")
        if "assigned_at" not in cols:
            con.execute("ALTER TABLE cases ADD COLUMN assigned_at TEXT")
        if "lead_routed_at" not in cols:
            con.execute("ALTER TABLE cases ADD COLUMN lead_routed_at TEXT")


def _next_case_id(con):
    row = con.execute("SELECT value FROM meta WHERE key='case_seq'").fetchone()
    n = (int(row["value"]) if row else 0) + 1
    con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('case_seq',?)", (str(n),))
    return f"CASE-{n:05d}"


def is_actionable(mention):
    """SOP §4.2: case all actionable items; aggregate routine appreciation (P4)."""
    if mention.get("relevant") is False:
        return False
    pri = (mention.get("priority") or "").upper()
    if pri in ("P1", "P2", "P3"):
        return True
    # P4/unknown: only case it if clearly negative (a complaint mis-rated low)
    return mention.get("sentiment") == "negative"


def create_case(mention):
    """Create a case from a mention dict. Returns case_id, or None if not actionable
    or one already exists for this mention."""
    if not is_actionable(mention):
        return None
    init_cases_db()
    with _conn() as con:
        exists = con.execute("SELECT case_id FROM cases WHERE mention_id=?",
                             (mention["id"],)).fetchone()
        if exists:
            return exists["case_id"]
        cid = _next_case_id(con)
        now = now_utc().isoformat()
        cat = (mention.get("category") or "other").lower()
        pri = (mention.get("priority") or "").upper()
        receipt = mention.get("occurred_at") or now
        try:
            fr_due = sla.first_response_due(load_config(), pri, receipt)
        except Exception:  # noqa: BLE001
            fr_due = None
        con.execute(
            """INSERT INTO cases
               (case_id, mention_id, platform, url, handle, text, category, priority,
                team, sentiment, detection_time, receipt_time, first_response_due,
                status, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (cid, mention["id"], mention.get("source"), mention.get("permalink"),
             mention.get("actor_name"), (mention.get("text") or "")[:2000], cat,
             pri, TEAM_BY_CATEGORY.get(cat, "Support"),
             mention.get("sentiment"), now, receipt, fr_due,
             "New", now, now))
    return cid


def update_case(case_id, **fields):
    """Update case fields; auto-stamps lifecycle timestamps."""
    allowed = {"status", "owner", "team", "next_update_due", "resolution_estimate",
               "final_action", "closure_reason", "notes", "priority"}
    sets, args = [], []
    with _conn() as con:
        cur = con.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not cur:
            return False
        now = now_utc().isoformat()
        # lifecycle timestamps
        if fields.get("status") == "Acknowledged" and not cur["first_response_time"]:
            sets.append("first_response_time=?"); args.append(now)
        # setting an owner (manual edit) = assignment, not acceptance
        if fields.get("owner") and fields.get("owner") != cur["owner"]:
            if not cur["assigned_at"]:
                sets.append("assigned_at=?"); args.append(now)
            if cur["status"] == "New":
                fields = dict(fields); fields["status"] = "Assigned"
        for k, v in fields.items():
            if k in allowed and v is not None:
                sets.append(f"{k}=?"); args.append(v)
        sets.append("updated_at=?"); args.append(now)
        args.append(case_id)
        con.execute(f"UPDATE cases SET {', '.join(sets)} WHERE case_id=?", args)
    return True


def assign_case(case_id, owner, team=None):
    """Assign a case to an owner (SOP §4). Sets status=Assigned + assigned_at.
    Does NOT mark acceptance — the owner accepts separately."""
    if not owner:
        return False
    init_cases_db()
    now = now_utc().isoformat()
    with _conn() as con:
        cur = con.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not cur:
            return False
        sets = ["owner=?", "status=?", "assigned_at=?", "updated_at=?"]
        args = [owner, "Assigned", now, now]
        if team:
            sets.append("team=?"); args.append(team)
        # reassigning to a different owner clears any prior acceptance
        if cur["owner"] and cur["owner"] != owner:
            sets.append("owner_acceptance_time=?"); args.append(None)
        args.append(case_id)
        con.execute(f"UPDATE cases SET {', '.join(sets)} WHERE case_id=?", args)
    return True


def accept_case(case_id, by=None):
    """Owner accepts/claims a case (SOP §4). Stamps owner_acceptance_time and
    moves an open case to 'In progress'. `by` self-assigns if unowned (claim)."""
    init_cases_db()
    now = now_utc().isoformat()
    with _conn() as con:
        cur = con.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not cur:
            return False
        sets, args = [], []
        if by and not cur["owner"]:
            sets.append("owner=?"); args.append(by)
            if not cur["assigned_at"]:
                sets.append("assigned_at=?"); args.append(now)
        if not cur["owner_acceptance_time"]:
            sets.append("owner_acceptance_time=?"); args.append(now)
        if cur["status"] in ("New", "Acknowledged", "Assigned"):
            sets.append("status=?"); args.append("In progress")
        sets.append("updated_at=?"); args.append(now)
        args.append(case_id)
        con.execute(f"UPDATE cases SET {', '.join(sets)} WHERE case_id=?", args)
    return True


def is_lead(d):
    """True if this mention/case is a business/partnership/sales lead (SOP §7)."""
    if d.get("relevant") is False:
        return False
    return (d.get("category") or "").strip().lower() in LEAD_CATEGORIES


def mark_lead_routed(case_id, when=None):
    init_cases_db()
    with _conn() as con:
        con.execute("UPDATE cases SET lead_routed_at=?, updated_at=? WHERE case_id=?",
                    (when or now_utc().isoformat(), now_utc().isoformat(), case_id))
    return True


def get_leads(limit=300):
    """Lead cases, newest first, with a routed flag."""
    init_cases_db()
    ph = ",".join("?" * len(LEAD_CATEGORIES))
    with _conn() as con:
        rows = [dict(r) for r in con.execute(
            f"SELECT * FROM cases WHERE LOWER(category) IN ({ph}) ORDER BY created_at DESC LIMIT ?",
            (*LEAD_CATEGORIES, limit)).fetchall()]
    for r in rows:
        r["routed"] = bool(r.get("lead_routed_at"))
    return rows


def roster():
    """Team member names for the assign dropdown (config.team.members)."""
    try:
        return load_config().get("team", {}).get("members", []) or []
    except Exception:  # noqa: BLE001
        return []


def _accept_state(c):
    """('accepted'|'awaiting'|'overdue'|'none', minutes) for the acceptance SLA."""
    if c.get("owner_acceptance_time"):
        return ("accepted", 0)
    if not c.get("owner") or c["status"] not in OPEN_STATUSES:
        return ("none", 0)
    start = c.get("assigned_at")
    try:
        due = sla.accept_due(load_config(), c.get("priority"), start) if start else None
    except Exception:  # noqa: BLE001
        due = None
    if not due:
        return ("awaiting", 0)
    st, mins = sla.sla_state(due, None)
    return ("overdue" if st == "breached" else "awaiting", mins)


def _is_overdue(c):
    if c["status"] not in OPEN_STATUSES:
        return False
    now = now_utc().isoformat()
    nud = c.get("next_update_due") or ""
    if nud and nud < now:
        return True
    frd = c.get("first_response_due") or ""
    if frd and not c.get("first_response_time") and frd < now:
        return True  # first-response SLA breached
    return False


def get_cases(status=None, priority=None, owner=None, limit=300):
    init_cases_db()
    q = "SELECT * FROM cases"
    where, args = [], []
    if status == "open":
        where.append("status IN (%s)" % ",".join("?" * len(OPEN_STATUSES))); args += OPEN_STATUSES
    elif status:
        where.append("status=?"); args.append(status)
    if priority:
        where.append("priority=?"); args.append(priority)
    if owner:
        where.append("owner=?"); args.append(owner)
    if where:
        q += " WHERE " + " AND ".join(where)
    q += " ORDER BY CASE priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 WHEN 'P3' THEN 3 ELSE 4 END, created_at DESC LIMIT ?"
    args.append(limit)
    with _conn() as con:
        rows = [dict(r) for r in con.execute(q, args).fetchall()]
    for r in rows:
        r["overdue"] = _is_overdue(r)
        try:
            st, mins = sla.sla_state(r.get("first_response_due"), r.get("first_response_time"))
        except Exception:
            st, mins = "none", None
        r["sla_state"] = st
        r["sla_mins"] = mins
        r["sla_label"] = sla.fmt_mins(mins) if mins is not None else ""
        ast, amins = _accept_state(r)
        r["accept_state"] = ast
        r["accept_label"] = sla.fmt_mins(amins) if amins else ""
    return rows


def get_case(case_id):
    init_cases_db()
    with _conn() as con:
        r = con.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
    return dict(r) if r else None


def case_stats():
    init_cases_db()
    with _conn() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM cases").fetchall()]
    by_status = {}
    by_priority = {}
    open_n = overdue_n = 0
    now = now_utc().isoformat()
    sla_due = sla_ok = 0
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        by_priority[r["priority"] or "?"] = by_priority.get(r["priority"] or "?", 0) + 1
        if r["status"] in OPEN_STATUSES:
            open_n += 1
            if _is_overdue(r):
                overdue_n += 1
        # First-response SLA compliance: count cases whose response deadline has fallen
        frd = r.get("first_response_due")
        frt = r.get("first_response_time")
        if frd and (frt or frd <= now):
            sla_due += 1
            if frt and frt <= frd:
                sla_ok += 1
    compliance = round(sla_ok / sla_due * 100) if sla_due else None
    return {"total": len(rows), "open": open_n, "overdue": overdue_n,
            "by_status": by_status, "by_priority": by_priority,
            "sla_compliance": compliance, "sla_due": sla_due, "sla_ok": sla_ok}


RESOLVED_STATUSES = ["Resolved", "Closed"]
LEAD_CATEGORIES = ("business", "lead", "partnership", "sales")


def daily_report(for_date=None):
    """SOP §5 daily SLA report metrics. for_date = 'YYYY-MM-DD' (local), default today."""
    init_cases_db()
    day = for_date or now_utc().strftime("%Y-%m-%d")
    now = now_utc().isoformat()
    with _conn() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM cases").fetchall()]

    open_cases = [r for r in rows if r["status"] in OPEN_STATUSES]
    new_today = [r for r in rows if (r.get("created_at") or "").startswith(day)]
    resolved_today = [r for r in rows
                      if r["status"] in RESOLVED_STATUSES
                      and (r.get("resolved_at") or r.get("closed_at") or r.get("updated_at") or "").startswith(day)]

    def is_complaint(r):
        return (r.get("category") or "") in ("complaint", "payment", "technical") or (r.get("sentiment") or "") == "negative"

    open_complaints = [r for r in open_cases if is_complaint(r)]
    overdue = [r for r in open_cases if _is_overdue(r)]
    escalations = [r for r in rows if (r.get("priority") or "").upper() == "P1"
                   and (r.get("created_at") or "").startswith(day)]
    leads_routed = [r for r in new_today if (r.get("category") or "") in LEAD_CATEGORIES]

    # first-response SLA compliance over cases whose deadline has fallen (all-time rolling)
    sla_due = sla_ok = 0
    for r in rows:
        frd = r.get("first_response_due")
        frt = r.get("first_response_time")
        if frd and (frt or frd <= now):
            sla_due += 1
            if frt and frt <= frd:
                sla_ok += 1
    compliance = round(sla_ok / sla_due * 100) if sla_due else None

    by_priority_open = {}
    for r in open_cases:
        by_priority_open[r["priority"] or "?"] = by_priority_open.get(r["priority"] or "?", 0) + 1

    return {
        "date": day,
        "sla_compliance": compliance, "sla_ok": sla_ok, "sla_due": sla_due,
        "open": len(open_cases),
        "open_complaints": len(open_complaints),
        "overdue": len(overdue),
        "overdue_cases": overdue[:5],
        "escalations": len(escalations),
        "new_today": len(new_today),
        "resolved_today": len(resolved_today),
        "leads_routed": len(leads_routed),
        "by_priority_open": by_priority_open,
    }
