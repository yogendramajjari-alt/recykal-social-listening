"""
LinkedIn logged-in reader (Playwright).

LinkedIn's official Community Management API is gated (partner-only), so this
reads brand mentions through a signed-in browser session instead: it runs a
LinkedIn *content search* for the brand keyword and scrapes the result posts.

⚠️ This uses automated access to LinkedIn with your own session — technically
against LinkedIn's ToS. Low frequency + your real session keeps risk small, but
it is non-zero. Best-effort scraping; selectors may need updating if LinkedIn
changes its DOM.

Usage:
  python linkedin_reader.py login    # one-time: a window opens, you log in
  fetch(cfg)                         # headless: returns raw mention dicts
"""
import os
import re
import time
from datetime import timedelta

from common import log, BASE_DIR, now_utc

PROFILE_DIR = os.path.join(BASE_DIR, "li_profile")


def _search_url(keyword):
    kw = keyword.replace(" ", "%20")
    return (f"https://www.linkedin.com/search/results/content/"
            f"?keywords={kw}&sortBy=%22date_posted%22")


def login():
    """One-time login: opens a window, waits until you're logged in (auto-detect,
    no keypress needed), then saves the session to PROFILE_DIR and closes."""
    from playwright.sync_api import sync_playwright
    os.makedirs(PROFILE_DIR, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE_DIR, headless=False,
            args=["--disable-blink-features=AutomationControlled"])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.linkedin.com/feed/")
        print(">>> Log into LinkedIn in the window. It saves automatically once your feed loads.")
        ok = False
        for _ in range(180):  # up to 6 minutes
            try:
                if "feed" in (page.url or "") and _logged_in(page):
                    ok = True
                    break
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(2000)
        page.wait_for_timeout(1500)
        ctx.close()
    print("Session saved." if ok else "Timed out — run login again.")
    return ok


_REL = {"m": "minutes", "h": "hours", "d": "days", "w": "weeks", "mo": "days", "yr": "days"}


def _rel_to_epoch(text):
    """Turn a LinkedIn relative time ('2h', '3d', '1w', '2mo', '1yr') into epoch."""
    if not text:
        return None
    m = re.search(r"(\d+)\s*(mo|yr|m|h|d|w)\b", text)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    mult = {"mo": 30, "yr": 365}.get(unit, 1)
    kw = _REL.get(unit, "days")
    delta = timedelta(**{kw: n * mult})
    return (now_utc() - delta).timestamp()


def _logged_in(page):
    url = page.url or ""
    return "login" not in url and "checkpoint" not in url and "authwall" not in url


def fetch(cfg):
    """Scrape LinkedIn content search for each keyword; return raw mention dicts."""
    from playwright.sync_api import sync_playwright
    li = cfg.get("linkedin", {})
    keywords = li.get("keywords", ["Recykal"])
    out, seen = [], set()
    if not os.path.isdir(PROFILE_DIR):
        log("LinkedIn reader: not logged in yet (run 'python linkedin_reader.py login').", "WARN")
        return []

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE_DIR, headless=True,
            args=["--disable-blink-features=AutomationControlled"])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            for kw in keywords:
                page.goto(_search_url(kw), timeout=45000)
                page.wait_for_timeout(4000)
                if not _logged_in(page):
                    log("LinkedIn reader: session expired — re-run 'python linkedin_reader.py login'.", "WARN")
                    break
                for _ in range(3):  # lazy-load a few screens
                    page.mouse.wheel(0, 2200)
                    page.wait_for_timeout(1500)
                cards = page.query_selector_all('div[data-urn*="urn:li:activity"]')
                for c in cards:
                    try:
                        urn = c.get_attribute("data-urn") or ""
                        if not urn or urn in seen:
                            continue
                        seen.add(urn)
                        full = (c.inner_text() or "").strip()
                        if "recykal" not in full.lower():
                            continue
                        actor = ""
                        a = c.query_selector(".update-components-actor__title, .update-components-actor__name")
                        if a:
                            actor = (a.inner_text() or "").split("\n")[0].strip()
                        tnode = c.query_selector(".update-components-actor__sub-description, time")
                        occ = _rel_to_epoch(tnode.inner_text() if tnode else "")
                        occ_iso = ""
                        if occ:
                            import datetime as _dt
                            occ_iso = _dt.datetime.utcfromtimestamp(occ).strftime("%Y-%m-%dT%H:%M:%SZ")
                        body = full
                        tx = c.query_selector(".update-components-text, .feed-shared-update-v2__description")
                        if tx:
                            body = (tx.inner_text() or full).strip()
                        out.append({
                            "id": f"li-{urn.split(':')[-1]}",
                            "source": "linkedin",
                            "action": "SHARE_MENTION",
                            "actor_name": actor or "LinkedIn user",
                            "actor_url": "",
                            "text": body[:1500],
                            "permalink": f"https://www.linkedin.com/feed/update/{urn}/",
                            "occurred_at": occ_iso,
                        })
                    except Exception:  # noqa: BLE001
                        continue
        finally:
            ctx.close()
    log(f"LinkedIn reader: {len(out)} mention(s) scraped.")
    return out


if __name__ == "__main__":
    import sys
    if "login" in sys.argv:
        login()
    else:
        from common import load_config
        for m in fetch(load_config()):
            print(m["actor_name"], "|", m["permalink"])
            print("   ", m["text"][:120].replace("\n", " "))
