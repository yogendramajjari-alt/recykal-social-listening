# Recykal Social Listening — Team Handover

**What it is:** an internal tool that (1) listens for mentions of Recykal across social platforms, (2) tracks our own content performance, and (3) runs the full **Social Media Monitoring & Response SOP** — priority, cases, SLAs, responses, ownership and lead routing.

**Dashboard:** http://127.0.0.1:8660 (currently runs on Narendra's laptop — see *Hosting* below)
**Daily digest:** posted to Slack **#social-listening** every morning at 9:00 IST
**Owner / SPOC:** Narendra (Executive SPOC) · Escalations: Ayesha + leadership
_Last updated: 8 Dec 2026_

---

## 1. What the dashboard gives you

| Page | What it's for |
|------|---------------|
| 🔔 **Mentions** | Every mention of Recykal across platforms, with AI sentiment, relevance filtering, a calendar and daily/platform split. |
| 🗂️ **Cases** | Each actionable mention becomes a case with priority (P1–P4), SLA timers, owner, status and suggested replies. |
| 🤝 **Leads** | Business/partnership enquiries, auto-routed to Sales on Slack. |
| 💬 **Response bank** | 20 pre-approved reply templates, one-click copy. |
| 📈 **Content performance** | Our own posts — followers, views, likes, comments, shares — per platform. |

---

## 2. Platform connection status (important)

| Platform | Status | Followers | What's live | What's missing |
|----------|--------|-----------|-------------|----------------|
| **Instagram** | ✅ Fully live | ~29.6K | Posts, views, likes, comments, shares, audience age/city | — |
| **YouTube** | ✅ Fully live | ~139K | Videos, views, likes, comments, subscribers | — |
| **Facebook** | ⚠️ Partial | ~2.7K | Followers, posts, **shares** | **Likes, comments** (needs a Meta permission) · **Views** (Meta deprecated this metric) |
| **LinkedIn** | ❌ Not connected | — | Nothing yet | Needs a Community Management API access token |
| **X / Twitter** | ⬜ Off | — | — | Paid API — out of scope for now |

### Why Facebook likes/comments are blank (not a bug)
Facebook Page engagement (likes/comments) sits behind a Meta permission (`pages_read_engagement`) that the app hasn't been **approved** for yet. Our token can read posts and shares but not likes/comments. Separately, Meta has **deprecated** per-post view/impression numbers for Pages & Reels, so views can't come back at all. Instagram works because its permissions were already usable.
**To fix likes/comments:** generate a Meta **System User token** with `pages_read_engagement` + `read_insights` (steps in `META_FACEBOOK_ACCESS.md`); if that still hits the gate, submit the app for **App Review → Advanced Access**. The dashboard fills in automatically once a valid token is added.

### Why LinkedIn is empty (not a bug)
LinkedIn org analytics need a **Community Management API** access token, which is partner-gated and currently disabled on the admin app. Once a token is added (`config.json → linkedin.access_token`, `enabled: true`), followers/posts/reposts/mentions populate automatically. Steps in `LINKEDIN_COMMUNITY_API_SETUP.md`.

---

## 3. The SOP workflow — how the team uses it

**Everything flows from a mention → case → response.**

1. **A mention comes in.** AI tags it with a **priority** and **category**, and scores sentiment & relevance (noise like "Recykal Premier League" cricket is filtered out).
   - **P1** = safety / fraud / PII / crisis → instant Slack escalation (`@channel`, Ayesha + leadership)
   - **P2** = complaint / payment / technical → urgent
   - **P3** = query / business enquiry
   - **P4** = appreciation (aggregated, not cased)
2. **A case opens automatically** for anything actionable (P1–P3 or a negative). It carries the SOP fields and a status lifecycle: New → Acknowledged → Assigned → In progress → Awaiting → Resolved → Closed.
3. **SLA timers** start on each case:
   - First-response targets — **P1 30m, P2 30m, P3 60m, P4 4h**
   - P1 runs 24/7; P2–P4 run on business hours (**Mon–Fri 9–18, Sat 9–13, Sun closed**, holidays skipped)
   - Each case shows ⏱ time-left / 🔴 breached / ✅ responded; the page shows an **SLA-met %**
4. **Assign & accept.** A lead **Assigns** a case to an owner (from the team roster); the owner **Accepts** (or **Claims** an unassigned one). Acceptance has its own SLA.
5. **Reply using the Response bank.** Each case shows **Suggested replies** matched to its category — click **Copy**, personalise, send.
6. **Leads** are auto-forwarded to Sales on Slack and listed on the Leads page.
7. **Every morning at 9:00** a Slack digest summarises mentions + a **Case & SLA report** (SLA %, open complaints, overdue, escalations, leads routed, and what needs attention).

---

## 4. Who does what (coverage)

- **Monitoring / first response:** social team, within the SLA windows above.
- **Escalations:** P1 and serious negatives → Ayesha + leadership (auto-flagged on Slack).
- **Complaints/payment/technical:** routed to the relevant team (Support / Finance / Tech) shown on each case.
- **Leads:** routed to Sales / BD.
- **Config & upkeep:** Narendra (tokens, coverage hours, roster, holidays live in `config.json`).

> Tunable without code, in `config.json`: SLA targets & coverage hours (`sla`), team roster (`team.members`), Slack channels (`slack`), response templates (`responses.json`).

---

## 5. What's done vs pending

**Done (all core SOP modules):** priority + escalation · case tracker · SLA timers + coverage hours · daily SLA report · response bank · assign/accept workflow · lead routing · AI sentiment & relevance · Instagram + YouTube fully live · black-gold dashboard.

**Pending / needs a decision:**
1. **Facebook likes/comments** — needs a Meta System User token (or App Review). *Action: Meta Business admin.*
2. **LinkedIn** — needs a Community Management API access token. *Action: LinkedIn admin.*
3. **Hosting / shared access** — the dashboard runs on Narendra's laptop today. To give the whole team always-on access (and clickable assign/accept buttons in Slack), it needs to be hosted (cloud/tunnel). *Action: decision + setup.*
4. **X / Twitter** — paid API; include only if budget is approved.

---

## 6. Quick reference

- **Dashboard:** http://127.0.0.1:8660
- **Slack channel:** #social-listening
- **Config file:** `config.json` (tokens, SLA, roster, Slack)
- **Response templates:** `responses.json`
- **Setup docs:** `SETUP.md`, `META_FACEBOOK_ACCESS.md`, `LINKEDIN_COMMUNITY_API_SETUP.md`
- **Developer handover:** `HANDOVER.md`

**Current snapshot (last refresh):** Instagram ~29.6K followers / 780 posts · YouTube ~139K subs / 131 videos · Facebook ~2.7K followers / 562 posts · 32 mentions captured · 2 open cases.
