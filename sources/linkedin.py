"""LinkedIn source adapter — wraps the Community Management API client.
In mock mode returns sample LinkedIn mentions so the pipeline runs without a token."""
from common import log
from store import get_meta, set_meta
import time

LABEL = "LinkedIn"


def is_enabled(cfg):
    return cfg.get("linkedin", {}).get("enabled", True) is not False


def fetch(cfg):
    if cfg["poller"].get("mock_mode", True):
        from mock_data import sample_for
        return sample_for("linkedin")

    # Logged-in reader mode (official Community Mgmt API is partner-gated)
    if cfg.get("linkedin", {}).get("mode") == "scraper":
        from linkedin_reader import fetch as _reader_fetch
        return _reader_fetch(cfg)

    from linkedin_client import LinkedInClient, MENTION_ACTIONS
    client = LinkedInClient(cfg)
    since = get_meta("last_poll_ms_linkedin")
    raw = client.fetch_notifications(since_ms=int(since) if since else None)
    raw = [r for r in raw if (r.get("action") in MENTION_ACTIONS or
                              r.get("notificationType") in MENTION_ACTIONS)]
    # resolve actor display fields up front so normalize() needs no client
    for r in raw:
        actor_urn = r.get("actor") or r.get("from") or ""
        info = client.resolve_actor(actor_urn)
        r.setdefault("actor_name", info.get("name", "Someone on LinkedIn"))
        r.setdefault("actor_url", info.get("profile_url", ""))
    set_meta("last_poll_ms_linkedin", int(time.time() * 1000))
    return raw
