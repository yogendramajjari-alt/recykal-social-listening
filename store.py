"""SQLite store: dedupe seen notifications + keep searchable mention history."""
import json
import sqlite3
from contextlib import contextmanager

from collections import defaultdict
from datetime import timedelta

from common import DB_PATH, now_utc, load_config


def _visible():
    """SQL fragment + params limiting the dashboard to recent, on-topic mentions.
    Driven by cfg['feed']: max_age_days (default 30) and hide_irrelevant (default True).
    Keeps the full history in the table; only what the dashboard SHOWS is filtered."""
    try:
        feed = load_config().get("feed", {}) or {}
    except Exception:  # noqa: BLE001
        feed = {}
    days = int(feed.get("max_age_days", 30))
    cutoff = (now_utc() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    clause = "occurred_at >= ?"
    params = [cutoff]
    if feed.get("hide_irrelevant", True):
        clause += " AND (relevant IS NULL OR relevant = 1)"
    return clause, params

SCHEMA = """
CREATE TABLE IF NOT EXISTS mentions (
    id            TEXT PRIMARY KEY,         -- stable hash of the notification
    source        TEXT DEFAULT 'linkedin',  -- linkedin / instagram / facebook / youtube / twitter
    kind          TEXT,                     -- post_mention / comment_mention / comment / share ...
    actor_name    TEXT,
    actor_headline TEXT,
    actor_url     TEXT,
    text          TEXT,                     -- the post/comment body
    permalink     TEXT,                     -- link to the post/comment
    occurred_at   TEXT,                     -- ISO timestamp of the activity
    captured_at   TEXT,                     -- when we first saw it
    sentiment     TEXT,                     -- positive / neutral / negative (AI)
    relevant      INTEGER DEFAULT 1,        -- 1 on-topic, 0 off-topic (AI)
    why           TEXT,                     -- one-line AI interpretation
    priority      TEXT,                     -- P1 / P2 / P3 / P4 (AI, per SOP)
    category      TEXT,                     -- complaint/payment/query/... (AI)
    delivered_slack INTEGER DEFAULT 0,
    delivered_email INTEGER DEFAULT 0,
    raw           TEXT                      -- raw JSON for debugging
);
CREATE INDEX IF NOT EXISTS idx_mentions_occurred ON mentions(occurred_at);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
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


def init_db():
    with _conn() as con:
        con.executescript(SCHEMA)
        # migrate older DBs that predate the multi-source column
        cols = [r[1] for r in con.execute("PRAGMA table_info(mentions)").fetchall()]
        if "source" not in cols:
            con.execute("ALTER TABLE mentions ADD COLUMN source TEXT DEFAULT 'linkedin'")
        for col, ddl in (("sentiment", "sentiment TEXT"),
                         ("relevant", "relevant INTEGER DEFAULT 1"),
                         ("why", "why TEXT"),
                         ("priority", "priority TEXT"),
                         ("category", "category TEXT")):
            if col not in cols:
                con.execute(f"ALTER TABLE mentions ADD COLUMN {ddl}")


def already_seen(mention_id):
    with _conn() as con:
        row = con.execute("SELECT 1 FROM mentions WHERE id = ?", (mention_id,)).fetchone()
        return row is not None


def save_mention(m):
    """Insert a mention dict (see summarizer.normalize). Ignores duplicates."""
    with _conn() as con:
        con.execute(
            """INSERT OR IGNORE INTO mentions
               (id, source, kind, actor_name, actor_headline, actor_url, text, permalink,
                occurred_at, captured_at, sentiment, relevant, why, priority, category, raw)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (m["id"], m.get("source", "linkedin"), m["kind"], m["actor_name"],
             m.get("actor_headline", ""), m.get("actor_url", ""), m.get("text", ""),
             m.get("permalink", ""), m.get("occurred_at", ""), now_utc().isoformat(),
             m.get("sentiment"),
             (1 if m.get("relevant", True) else 0),
             m.get("why"), m.get("priority"), m.get("category"),
             json.dumps(m.get("raw", {}))),
        )


_SNAP_COLS = ["id", "source", "kind", "actor_name", "actor_headline", "actor_url",
              "text", "permalink", "occurred_at", "captured_at", "sentiment",
              "relevant", "why", "priority", "category"]


def export_snapshot():
    """Full mention history (display columns only, no raw blobs) for a committed
    snapshot so the hosted build can accumulate across runs instead of starting
    from an empty DB each time."""
    with _conn() as con:
        rows = con.execute(
            f"SELECT {', '.join(_SNAP_COLS)} FROM mentions ORDER BY occurred_at"
        ).fetchall()
        return [dict(r) for r in rows]


def import_snapshot(rows):
    """Seed the DB from a snapshot, skipping ids already present. Returns count added."""
    added = 0
    placeholders = ", ".join("?" * len(_SNAP_COLS))
    with _conn() as con:
        existing = {r[0] for r in con.execute("SELECT id FROM mentions").fetchall()}
        for m in rows or []:
            mid = m.get("id")
            if not mid or mid in existing:
                continue
            con.execute(
                f"INSERT OR IGNORE INTO mentions ({', '.join(_SNAP_COLS)}, raw) "
                f"VALUES ({placeholders}, '{{}}')",
                [m.get(c) for c in _SNAP_COLS])
            existing.add(mid)
            added += 1
    return added


def mark_delivered(mention_id, slack=False, email=False):
    sets = []
    if slack:
        sets.append("delivered_slack = 1")
    if email:
        sets.append("delivered_email = 1")
    if not sets:
        return
    with _conn() as con:
        con.execute(f"UPDATE mentions SET {', '.join(sets)} WHERE id = ?", (mention_id,))


def recent_mentions(limit=200, source=None):
    vis, vp = _visible()
    with _conn() as con:
        if source:
            rows = con.execute(
                f"SELECT * FROM mentions WHERE source = ? AND {vis} "
                "ORDER BY occurred_at DESC, captured_at DESC LIMIT ?",
                (source, *vp, limit)).fetchall()
        else:
            rows = con.execute(
                f"SELECT * FROM mentions WHERE {vis} "
                "ORDER BY occurred_at DESC, captured_at DESC LIMIT ?",
                (*vp, limit)).fetchall()
        return [dict(r) for r in rows]


def stats():
    vis, vp = _visible()
    with _conn() as con:
        total = con.execute(f"SELECT COUNT(*) c FROM mentions WHERE {vis}", vp).fetchone()["c"]
        by_source = con.execute(
            f"SELECT source, COUNT(*) c FROM mentions WHERE {vis} GROUP BY source ORDER BY c DESC", vp
        ).fetchall()
        by_sent = con.execute(
            f"SELECT COALESCE(sentiment,'unrated') s, COUNT(*) c FROM mentions WHERE {vis} GROUP BY s", vp
        ).fetchall()
        by_pri = con.execute(
            f"SELECT COALESCE(priority,'?') p, COUNT(*) c FROM mentions WHERE {vis} GROUP BY p", vp
        ).fetchall()
        return {"total": total,
                "by_source": {r["source"]: r["c"] for r in by_source},
                "by_sentiment": {r["s"]: r["c"] for r in by_sent},
                "by_priority": {r["p"]: r["c"] for r in by_pri}}


def new_today_counts():
    """Mentions first captured today (UTC), overall + split by source."""
    today = now_utc().strftime("%Y-%m-%d")
    vis, vp = _visible()
    with _conn() as con:
        rows = con.execute(
            f"SELECT source, COUNT(*) c FROM mentions "
            f"WHERE substr(captured_at,1,10)=? AND {vis} GROUP BY source",
            (today, *vp)).fetchall()
    by = {r["source"]: r["c"] for r in rows}
    return {"total": sum(by.values()), "by_source": by, "date": today}


def day_breakdown(days=14):
    """Per-day counts (most recent first), overall + split by source, for N days."""
    vis, vp = _visible()
    with _conn() as con:
        rows = con.execute(
            f"SELECT substr(captured_at,1,10) d, source, COUNT(*) c "
            f"FROM mentions WHERE {vis} GROUP BY d, source", vp).fetchall()
    data = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r["d"]:
            data[r["d"]][r["source"]] += r["c"]
    out = []
    for i in range(days):
        day = (now_utc() - timedelta(days=i)).strftime("%Y-%m-%d")
        by = dict(data.get(day, {}))
        out.append({"date": day, "total": sum(by.values()), "by_source": by})
    return out  # most recent first


def calendar_counts(year=None, month=None):
    """{day_number: count} for the given month (default current UTC month)."""
    n = now_utc()
    year = year or n.year
    month = month or n.month
    prefix = f"{year:04d}-{month:02d}"
    vis, vp = _visible()
    with _conn() as con:
        rows = con.execute(
            f"SELECT CAST(substr(captured_at,9,2) AS INTEGER) d, COUNT(*) c "
            f"FROM mentions WHERE substr(captured_at,1,7)=? AND {vis} GROUP BY d",
            (prefix, *vp)).fetchall()
    return {r["d"]: r["c"] for r in rows}, year, month


def get_meta(key, default=None):
    with _conn() as con:
        row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_meta(key, value):
    with _conn() as con:
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                    (key, str(value)))
