# Recykal Social Listening — Handover

**Project:** `~/recykal-linkedin-mentions` · **Dashboard:** http://127.0.0.1:8660 · **Stack:** Python 3.14 + Flask + SQLite (`mentions.db`), Playwright optional. Windows, **no admin rights** (portable only). Runs 24/7 via a watchdog started from the Windows Startup folder.

> ⚠️ **Secrets are in `config.json` (gitignored-style, never commit/share its values).** This doc references field names only. Do not print tokens/keys.

---

## 1. What this tool does
Two jobs on one dashboard:
1. **Mentions** (`/`) — when **others** mention/tag/comment "Recykal" on social → real-time **Slack alert + dashboard**, with AI relevance filter, sentiment, "why", and urgent routing for negatives.
2. **Content performance** (`/content`, `/platform/<name>`) — **our own** posts/reels + metrics (followers, views, likes, comments, shares), Instagram audience age/location, refreshed every 24h.

Plus a **daily 9am Slack digest** (overall/new/day-wise/split + YouTube channel block + Gemini exec summary).

---

## 2. Platform status (as of handover)
| Platform | Mentions | Own content | Notes |
|---|---|---|---|
| **YouTube** | ✅ live (video + comment keyword search) | ✅ live (139K subs, ~131 videos, real views/likes/comments) | Search throttled hourly (quota). Own-channel id in `youtube.channel_id`. |
| **Instagram** | ✅ live (@-tags + own-post comment scan) | ✅ live (~775 posts, followers, views=reach on recent ~150, real age+location) | Token in `instagram.access_token`, `ig_user_id`. |
| **Facebook** | ⛔ `/tagged` needs `pages_read_user_content` | ⚠️ posts+followers+shares live (~557); **likes/comments need `pages_read_user_content`, views need `read_insights`**; **Meta DEPRECATED FB impression metrics** (views unavailable at post level, mostly Reels) | Page token derived from the IG token via `/me/accounts`. Flip `facebook.advanced_access=true` once token upgraded. |
| **LinkedIn** | ⛔ not connected | ⛔ | **Community Management API is gated/disabled** on the account (partner-only). `linkedin.enabled=false`, `mode="api"`. Client ID/Secret + org id 13741809 are wired; needs the product approved → then `get_token.py`. See `LINKEDIN_COMMUNITY_API_SETUP.md`. A Playwright logged-in-reader exists (`linkedin_reader.py`, `mode="scraper"`) but was dropped (no login). |
| **X/Twitter** | ⛔ off | — | Paid API only (~$200/mo). `twitter.enabled=false`. |

**The honest limit:** official APIs only catch @-tagged/keyword mentions; the tool surfaces mentions + lets humans reply (no auto-posting — API/policy). FB views are a Meta API removal, not a bug.

---

## 3. Architecture / key files
- `poller.py` — main loop (every 180s). Gathers from `sources/`, dedups, AI-enriches, **relevance-filters**, **new-only cutoff** (`alerts_since`), dispatches to Slack, fires digest + content refresh on schedule. CLI: `--once`, `--test-delivery`, `--digest`, `--content`.
- `sources/` — one adapter per platform (`linkedin, instagram, facebook, youtube, twitter`), each `is_enabled(cfg)` + `fetch(cfg)`. `__init__.py` has `REGISTRY` + `META`.
- `content.py` — own-content fetchers (`_fetch_instagram`, `_fetch_facebook`, `fetch_youtube_channel`, `_fetch_linkedin` stub), `channel_stats`, `youtube_channel_stats`, `posts_by_month`, `top_posts`, `snapshot_daily` (trend data), per-platform live/mock in `refresh_all`.
- `content_mock.py` — sample data (only used before a platform is live).
- `summarizer.py` — `normalize()` + `enrich_with_ai()` (Gemini: RELEVANT/SENTIMENT/WHY).
- `store.py` — SQLite: mentions (now with `sentiment/relevant/why` cols), `meta` kv, analytics (`day_breakdown`, `calendar_counts`, `new_today_counts`).
- `notifiers/slack.py` — Block Kit card, platform-aware labels, **urgent routing** (negative → `@channel`, optional `slack.urgent_webhook`). `notifiers/email.py` — Resend (OFF).
- `digest.py` — daily Slack digest + YouTube block + Gemini summary.
- `dashboard.py` — Flask: `/`, `/content`, `/platform/<name>`, `/run-now`, `/content/refresh`. Templates in `templates/` (dark **black-gold** theme via `static/premium.css`; real Recykal logo `static/recykal-logo-black.svg`).
- `linkedin_client.py` + `get_token.py` — official LinkedIn API path (for when approved).
- `linkedin_reader.py` — Playwright logged-in reader (scraper fallback, currently unused).
- `autostart/` — `watchdog.py` (keeps poller+dashboard alive, self-healing, hardened), `SocialListening.vbs` (in Windows Startup), `install.ps1`/`uninstall.ps1`.
- Docs: `SETUP.md` (per-platform API setup), `META_FACEBOOK_ACCESS.md`, `LINKEDIN_COMMUNITY_API_SETUP.md`.

---

## 4. How to run / operate
- **Autostart (already installed):** `SocialListening.vbs` in `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup` → launches `autostart/watchdog.py` → keeps **1 poller + 1 dashboard** alive on sign-in.
- **Start manually now:** run that VBS (`wscript SocialListening.vbs`), or `start_dashboard.bat` + `start_poller.bat`.
- **If down:** check processes (`python.exe` running `poller.py`/`dashboard.py`, `pythonw.exe` running `watchdog.py`). Kill stray `dashboard.py` duplicates (watchdog now kills-before-relaunch, applies on restart), then relaunch the VBS. Nothing on 8660 + watchdog=0 ⇒ relaunch VBS.
- **Registered in FRIDAY** Master Agent dashboard (`~/.claude/EPR/master-agent/registry.py`, id `social_listening`) + `restart_commands.py`.
- **Log every change** to the Work Log: `python C:\Users\yogendra.majjari\work-log\log.py add "..." --type update --project recykal-linkedin-mentions --details "..."` (standing rule).

### Gotchas
- **YouTube quota (10k/day):** keyword search = 100 units, so it's throttled to hourly (`youtube.search_interval_seconds`). Don't remove the throttle or it 429s.
- **IG/FB token expires ~60 days** → get a **System User token** (never-expiring) per `META_FACEBOOK_ACCESS.md`.
- **Dashboard duplicate processes** caused one outage — watchdog now handles it; still verify "1 each" after any manual restart.
- Templates auto-reload; `config.json`/route/py changes need the poller/dashboard **restarted** (kill → watchdog relaunches).

---

## 5. What's DONE
Mentions→Slack+dashboard (IG/YT live), AI relevance + sentiment + why + urgent routing, comment mentions (YT/IG), content analytics + per-platform detail pages (big round follower, tiles, newest-first post tables), daily AI digest with YouTube block, dark black-gold premium UI, 24/7 autostart + self-healing watchdog, sentiment shown on dashboard, "Views" labeling (FB marked Meta-deprecated).

## 6. What's PENDING — next work (prioritised)
**Platform access (external, not code):**
- **LinkedIn:** admin to enable Community Management API (verify app vs Page → request product) → then OAuth. Guide: `LINKEDIN_COMMUNITY_API_SETUP.md`.
- **Facebook full metrics:** System User token with `pages_read_user_content` + `read_insights` → set `facebook.advanced_access=true`. Guide: `META_FACEBOOK_ACCESS.md`.

**SOP build (turn listening → listening + response/case-management, per the Social Media Monitoring SOP):**
1. ✅ **DONE — Priority auto-classify P1–P4 + category** (Gemini in `enrich_with_ai`; `priority`/`category` cols; dashboard badges + priority row).
2. ✅ **DONE — Priority escalation** (`slack.py`: P1 → double-alert `@channel` "escalate to Ayesha+leadership"; P2/negative → urgent card; optional `slack.urgent_webhook`).
3. ✅ **DONE — Case tracker** (`cases.py` + `/cases` dashboard). cases table, auto-opens from actionable mentions (P1–P3/complaints), status lifecycle + auto-timestamps, team auto-routed by category, inline update form. `case_stats()` gives total/open/overdue.
4. ✅ **DONE — SLA timers + coverage hours** (`sla.py` + `cases.py` + `/cases`). First-response targets P1 30m / P2 30m / P3 60m / P4 240m; P1 clock runs 24/7 elapsed, P2–P4 run on business time inside IST coverage windows (Mon–Fri 9–18, Sat 9–13, Sun closed) and skip holidays. `first_response_due` computed on case creation (+ backfill), breach detection, per-case SLA badge (Responded / Respond in Xh / SLA breached) and an "SLA met %" KPI. Coverage/targets/holidays tunable in `config.json → sla`.
5. ✅ **DONE — Daily SLA report** (`cases.daily_report()` + `digest.py`). The 9am Slack digest now carries a "Case & SLA report" section: first-response SLA met % (traffic-light icon), open cases, open complaints, overdue, new today, resolved today, P1 escalations today, leads routed, open-by-priority, plus a top-5 "needs attention" overdue list.
6. ✅ **DONE — Response bank** (`responses.json` + `responses.py` + `/responses`). 20 pre-approved Recykal-tone templates across 8 scenarios (appreciation, query, business/lead, complaint, payment, technical, negative/crisis, off-topic), each tagged P1–P4, editable live in `responses.json` (no code). New `/responses` page with one-click copy; each case on `/cases` shows category-matched "Suggested replies" with copy buttons (negatives also get the softer complaint-ack). `{name}` auto-fills the handle.
7. ✅ **DONE — Assign/Accept workflow** (`cases.py` `assign_case`/`accept_case` + `/cases/assign` & `/cases/accept` + `/cases` UI). Lead **Assigns** a case (→ status Assigned + `assigned_at`, not yet accepted); owner **Accepts** or **Claims** it (→ `owner_acceptance_time` + status In progress); **Reassign** to a new owner clears prior acceptance. Acceptance SLA (`config.json → sla.accept_minutes` P1 15 / P2 30 / P3 60 / P4 120, same business-hours clock) drives per-case badges: ⏳ awaiting acceptance (Xm left) / acceptance overdue / ✅ accepted. Dropdown names come from `config.json → team.members`. **Note:** this turn also fixed a latent bug in `sla._parse` that shifted naive timestamps by system-local tz (IST), which had been skewing every SLA clock by 5h30m — first-response badges are now accurate too.
8. **Hosting/shared access** (team needs it off localhost; no-admin → cloud/tunnel) — ~1–2 days; also enables Slack assign/accept buttons.
9. ✅ **DONE — Lead routing** (`cases.is_lead` + `notifiers.slack.send_lead` + `poller.py` + `/leads`). Business/partnership/sales mentions are auto-detected and auto-routed to Sales/BD on Slack with a "🤝 New business lead" card (to `slack.leads_webhook`, falling back to the main webhook until a dedicated sales channel is set). Each lead routes once on case creation and stamps `lead_routed_at` (new column) to avoid double-sends. New `/leads` page: KPIs (total / routed / not-yet-routed), per-lead cards, and a manual **Route to sales** button to re-send. Set `config.json → slack.leads_webhook` to point leads at a dedicated channel.

Also pending from before the SOP: **Phase-2 reporting** (`/report` exec page with trend charts + best-content + AI summary) — store funcs `posts_by_month`/`top_posts`/`snapshot_daily`/`follower_series` already exist; route + template not built yet. Optional: more frequent content refresh, sentiment filter on feed.

---

## 7. For the next account/session
1. Read this file + `SETUP.md`. Open http://127.0.0.1:8660 to see live state.
2. Secrets are in `config.json` on this machine — the next session needs that machine (or the keys re-supplied). Don't commit secrets.
3. Pick up from §6. Start with **Priority + Escalation** (small, high value), then the **Case tracker** backbone.
4. Log every change to the Work Log; keep it registered in FRIDAY.
